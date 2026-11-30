/**
 * DarwishMedia — autonomous publishing for Darwish Guitar (separate project; nothing shared with Ofek et Tal).
 * Drive folder (Eran's raw videos) → ?api=list → GitHub darwish-render renders → out branch (raw URLs)
 * → Buffer (TikTok + Instagram, own Buffer account/API key) + YouTube (this Google account) + daily Facebook-share email.
 * Script properties (Tal adds by hand): BUFFER_KEY. Advanced service: YouTube Data API v3.
 * Run once: setup().  Test: bufferTest(), autoFill(), ytDaily(), healthCloud().
 */
var CFG = {
  RAW: 'https://raw.githubusercontent.com/darwishguitar/darwish-render/out/',
  FOLDER_ID: '1S4H2QhwSSHakAt1XTgfL_I8yHiQK58tx',
  TZ: 'Europe/Paris',                                    // audience abroad
  SLOTS: { tiktok: ['09:30', '13:30', '19:30'], instagram: ['12:15', '18:45'] },   // 30.11: max output – 3 TikTok + 2 IG a day
  QUEUE_MAX: 8,                                          // Buffer free plan: 10 scheduled per channel
  YT_SHORTS_PER_DAY: 3, YT_LONG_PER_DAY: 1,
  MAIL_TO: 'taldro@gmail.com,darwishguitar@gmail.com',   // daily "new videos + Facebook share" email
  ALERT_TO: 'taldro@gmail.com',                          // problems only
  SITE: 'https://darwishguitar.com', WA: 'https://wa.me/12603467218', PHONE: '+1 (260) 346-7218',
  YT_CHANNEL: 'https://www.youtube.com/@DarwishGuitar'
};
var P = PropertiesService.getScriptProperties();

/* ---------------- web API ---------------- */
function doGet(e) {
  var api = (e && e.parameter && e.parameter.api) || '';
  var out;
  if (api === 'list') { P.setProperty('LAST_LIST', String(Date.now())); out = { files: listDrive_() }; }
  else if (api === 'health') out = JSON.parse(P.getProperty('HEALTH') || '{}');
  else if (api === 'videos') out = { videos: ytLog_(200) };
  else out = { ok: true, name: 'DarwishMedia' };
  return ContentService.createTextOutput(JSON.stringify(out)).setMimeType(ContentService.MimeType.JSON);
}

function listDrive_() {
  var it = DriveApp.getFolderById(CFG.FOLDER_ID).getFiles(), res = [];
  while (it.hasNext()) {
    var f = it.next(), m = f.getMimeType();
    if (m.indexOf('video/') !== 0) continue;
    try { if (f.getSharingAccess() !== DriveApp.Access.ANYONE_WITH_LINK) f.setSharing(DriveApp.Access.ANYONE_WITH_LINK, DriveApp.Permission.VIEW); } catch (x) {}
    res.push({ id: f.getId(), name: f.getName(), size: f.getSize(), created: f.getDateCreated().getTime() });
  }
  return res.sort(function (a, b) { return a.created - b.created; });
}

/* ---------------- log sheet (state) ---------------- */
function sheet_() {
  var id = P.getProperty('LOG_ID'), ss;
  if (id) { try { ss = SpreadsheetApp.openById(id); } catch (x) {} }
  if (!ss) {
    ss = SpreadsheetApp.create('Darwish Media – log');
    ss.getSheets()[0].setName('Log').appendRow(['time', 'channel', 'video', 'status', 'ref', 'dueAt/title']);
    P.setProperty('LOG_ID', ss.getId());
  }
  return ss.getSheetByName('Log');
}
function log_(ch, vid, status, ref, extra) { sheet_().appendRow([new Date(), ch, vid, status, ref || '', extra || '']); }
function done_(ch) {
  var v = sheet_().getDataRange().getValues(), s = {};
  for (var i = 1; i < v.length; i++) if (v[i][1] === ch && v[i][3] === 'ok') s[v[i][2]] = 1;
  return s;
}
function ytLog_(n) {
  var v = sheet_().getDataRange().getValues(), r = [];
  for (var i = v.length - 1; i > 0 && r.length < n; i--)
    if (v[i][1] === 'youtube' && v[i][3] === 'ok') r.push({ ytId: v[i][4], title: v[i][5], id: v[i][2], date: new Date(v[i][0]).toISOString() });
  return r;
}

/* ---------------- rendered videos (raw out branch, never the GitHub API) ---------------- */
function videos_() {
  var r = UrlFetchApp.fetch(CFG.RAW + 'upload.txt', { muteHttpExceptions: true });
  if (r.getResponseCode() !== 200) throw new Error('upload.txt ' + r.getResponseCode());
  return r.getContentText().split('\n').map(function (s) { return s.trim(); }).filter(String);
}
function meta_(id) {
  var c = CacheService.getScriptCache(), k = 'm_' + id, s = c.get(k);
  if (!s) { s = UrlFetchApp.fetch(CFG.RAW + 'videos/' + id + '.json').getContentText(); c.put(k, s, 21600); }
  return JSON.parse(s);
}
function isShort_(id) { return /s\d+$/.test(id); }
function isLong_(id) { return /L$/.test(id); }

/* ---------------- Buffer (own account) ---------------- */
function key_() { var k = P.getProperty('BUFFER_KEY'); if (!k) throw new Error('BUFFER_KEY missing'); return k; }
function gql_(q, v) {
  var r = UrlFetchApp.fetch('https://api.buffer.com', { method: 'post', contentType: 'application/json',
    headers: { Authorization: 'Bearer ' + key_() }, payload: JSON.stringify({ query: q, variables: v || {} }), muteHttpExceptions: true });
  var b = JSON.parse(r.getContentText() || '{}');
  if (r.getResponseCode() !== 200 || b.errors) throw new Error('Buffer ' + r.getResponseCode() + ' ' + JSON.stringify(b.errors || b).slice(0, 300));
  return b.data;
}
function org_() {
  var o = P.getProperty('BUF_ORG');
  if (!o) { o = gql_('{ account { organizations { id } } }').account.organizations[0].id; P.setProperty('BUF_ORG', o); }
  return o;
}
function channels_() {   // { tiktok: id, instagram: id, ... }
  var c = P.getProperty('BUF_CH');
  if (c) return JSON.parse(c);
  var m = {};
  gql_('{ channels(input: { organizationId: "' + org_() + '" }) { id service isQueuePaused } }').channels
    .forEach(function (x) { if (!m[x.service]) m[x.service] = x.id; });
  P.setProperty('BUF_CH', JSON.stringify(m));
  return m;
}
function bufPosts_(ch) {
  var d = gql_('{ posts(first: 60, input: { organizationId: "' + org_() + '", filter: { channelIds: ["' + ch + '"] } }) { edges { node { id status dueAt error { message } } } } }');
  return ((d.posts && d.posts.edges) || []).map(function (e) { return e.node; });
}
function post_(service, chId, id, dueIso) {
  var m = meta_(id);
  var input = { channelId: chId, text: m.caption, mode: 'customScheduled', dueAt: dueIso, schedulingType: 'automatic',
                needsApproval: false, assets: [{ video: { url: CFG.RAW + 'videos/' + id + '.mp4' } }] };
  if (service === 'instagram') input.metadata = { instagram: { type: 'reel', shouldShareToFeed: true } };
  var r = gql_('mutation($i: CreatePostInput!) { createPost(input: $i) { __typename ... on PostActionSuccess { post { id dueAt status } } ... on MutationError { message } } }', { i: input }).createPost;
  if (r.__typename !== 'PostActionSuccess') throw new Error(r.message || r.__typename);
  return r.post.id;
}

/* local slot → ISO with the right offset for that day */
function iso_(day, hm) {
  var d = Utilities.formatDate(day, CFG.TZ, 'yyyy-MM-dd'), z = Utilities.formatDate(day, CFG.TZ, 'XXX');
  return new Date(d + 'T' + hm + ':00' + z).toISOString();
}

function autoFill() {
  var lock = LockService.getScriptLock(); if (!lock.tryLock(30000)) return;
  try {
    var ch = channels_(), all = videos_().filter(isShort_), extra = (P.getProperty('EXTRA') || '').split(',').filter(String);
    var queued = {}, taken = [];
    Object.keys(CFG.SLOTS).forEach(function (s) {
      if (!ch[s]) return;
      queued[s] = bufPosts_(ch[s]).filter(function (p) { return p.status === 'scheduled' || p.status === 'sending'; });
      queued[s].forEach(function (p) { taken.push(new Date(p.dueAt).getTime()); });
    });
    Object.keys(CFG.SLOTS).forEach(function (s) {
      if (!ch[s]) return;
      var need = CFG.QUEUE_MAX - queued[s].length; if (need <= 0) return;
      var done = done_(s), pool = extra.concat(all).filter(function (id, i, a) { return a.indexOf(id) === i && !done[id] && all.indexOf(id) >= 0; });
      for (var d = 0; d < 7 && need > 0 && pool.length; d++) {
        var day = new Date(Date.now() + d * 864e5);
        CFG.SLOTS[s].forEach(function (hm) {
          if (need <= 0 || !pool.length) return;
          var iso = iso_(day, hm), t = new Date(iso).getTime();
          if (t < Date.now() + 20 * 60e3) return;
          if (taken.some(function (x) { return Math.abs(x - t) < 15 * 60e3; })) return;   // never two posts at the same time
          var id = pool.shift();
          try { var pid = post_(s, ch[s], id, iso); log_(s, id, 'ok', pid, iso); taken.push(t); need--; }
          catch (e) { log_(s, id, 'error', '', String(e).slice(0, 300)); }
        });
      }
      if (extra.length) P.setProperty('EXTRA', extra.filter(function (id) { return !done_(s)[id]; }).join(','));
    });
  } finally { lock.releaseLock(); }
}

/* ---------------- YouTube (this account, advanced service) ---------------- */
function ytUpload_(id) {
  var m = meta_(id), blob = UrlFetchApp.fetch(CFG.RAW + 'videos/' + id + '.mp4').getBlob().setName(id + '.mp4');
  var title = (m.title + (isShort_(id) ? ' #shorts' : ' | Darwish Guitar live')).slice(0, 95);
  var desc = m.caption + '\n\n🎸 ' + CFG.SITE + '\n💬 WhatsApp ' + CFG.WA + '\n▶ ' + CFG.YT_CHANNEL;
  var v = YouTube.Videos.insert({ snippet: { title: title, description: desc, categoryId: '10',
      tags: ['Darwish Guitar', 'world music', 'mediterranean guitar', 'levantine', 'instrumental', 'darbuka', 'live music'] },
    status: { privacyStatus: 'public', selfDeclaredMadeForKids: false } }, 'snippet,status', blob);
  log_('youtube', id, 'ok', v.id, title);
  return v.id;
}
function ytDaily() {
  var done = done_('youtube'), all = videos_().filter(function (id) { return !done[id]; });
  var s = all.filter(isShort_).slice(0, CFG.YT_SHORTS_PER_DAY), l = all.filter(isLong_).slice(0, CFG.YT_LONG_PER_DAY);
  s.concat(l).forEach(function (id) { try { ytUpload_(id); } catch (e) { log_('youtube', id, 'error', '', String(e).slice(0, 300)); } });
}

/* ---------------- Facebook: manual share email (only when there is something new) ---------------- */
function fbMail() {
  var since = Date.now() - 26 * 3600e3, v = ytLog_(20).filter(function (x) { return new Date(x.date).getTime() > since; });
  if (!v.length) return;
  var rows = v.map(function (x) {
    var u = 'https://youtu.be/' + x.ytId;
    return '<tr><td style="padding:14px;border-bottom:1px solid #333"><b style="color:#E8C46A">' + x.title + '</b><br>' +
      '<a href="' + u + '" style="color:#fff">' + u + '</a><br><br>' +
      '<a href="https://www.facebook.com/sharer/sharer.php?u=' + encodeURIComponent(u) + '" style="background:#1877F2;color:#fff;padding:10px 18px;border-radius:8px;text-decoration:none">Share on Facebook</a> ' +
      '<a href="https://wa.me/?text=' + encodeURIComponent(x.title + ' ' + u) + '" style="background:#25D366;color:#fff;padding:10px 18px;border-radius:8px;text-decoration:none">WhatsApp status</a></td></tr>';
  }).join('');
  MailApp.sendEmail({ to: CFG.MAIL_TO, subject: '🎸 Darwish Guitar – new videos to share (' + v.length + ')',
    htmlBody: '<div style="background:#0b0b0d;color:#eee;font-family:Georgia,serif;padding:20px"><h2 style="color:#E8C46A">DARWISH GUITAR</h2><table width="100%">' + rows + '</table></div>' });
}

/* ---------------- health (email ONLY on problems) ---------------- */
function healthCloud() {
  var c = {}, bad = [];
  function chk(name, fn) { try { var r = fn(); c[name] = r === true ? 'ok' : r; if (r !== true) bad.push(name + ': ' + r); } catch (e) { c[name] = 'error ' + e; bad.push(name + ': ' + e); } }
  var files = 0;
  chk('drive', function () { files = listDrive_().length; return true; });
  chk('github-list-call', function () { var t = +P.getProperty('LAST_LIST') || 0; return (Date.now() - t < 8 * 3600e3) || !files ? true : 'GitHub did not read the Drive list for 8h'; });
  var vids = [];
  chk('rendered', function () { vids = videos_(); return vids.length || !files ? true : 'Drive has videos but nothing rendered yet'; });
  chk('rendered-new', function () {
    var prev = JSON.parse(P.getProperty('H_COUNT') || '{"n":0,"t":0}');
    if (vids.length !== prev.n) { P.setProperty('H_COUNT', JSON.stringify({ n: vids.length, t: Date.now() })); return true; }
    return Date.now() - prev.t < 3 * 864e5 ? true : 'no new video rendered for 3 days (remix machine stopped?)';
  });
  var ch = {};
  chk('buffer-api', function () { ch = channels_(); return true; });
  Object.keys(CFG.SLOTS).forEach(function (s) {
    chk('buffer-' + s, function () {
      if (!ch[s]) return 'channel not connected in Buffer';
      var p = bufPosts_(ch[s]), q = p.filter(function (x) { return x.status === 'scheduled'; }).length;
      var err = p.filter(function (x) { return x.error && x.error.message; });
      if (err.length) return 'post error: ' + err[0].error.message;
      return q > 0 || !vids.length ? true : 'queue empty';
    });
  });
  chk('youtube', function () {
    var y = ytLog_(1); if (!vids.length) return true;
    return y.length && Date.now() - new Date(y[0].date).getTime() < 2 * 864e5 ? true : 'no YouTube upload for 2 days';
  });
  chk('triggers', function () { var n = ScriptApp.getProjectTriggers().length; return n >= 5 ? true : 'only ' + n + ' triggers – run setup()'; });
  var h = { time: new Date().toISOString(), ok: !bad.length, checks: c };
  P.setProperty('HEALTH', JSON.stringify(h));
  if (bad.length) MailApp.sendEmail(CFG.ALERT_TO, '⚠️ Darwish media – problem', bad.join('\n') + '\n\n' + ScriptApp.getService().getUrl() + '?api=health');
}

/* ---------------- install ---------------- */
function setup() {
  ScriptApp.getProjectTriggers().forEach(function (t) { ScriptApp.deleteTrigger(t); });
  ScriptApp.newTrigger('autoFill').timeBased().everyHours(4).create();
  ScriptApp.newTrigger('ytDaily').timeBased().everyDays(1).atHour(14).create();
  ScriptApp.newTrigger('fbMail').timeBased().everyDays(1).atHour(9).create();
  ScriptApp.newTrigger('healthCloud').timeBased().everyDays(1).atHour(10).create();
  ScriptApp.newTrigger('healthCloud').timeBased().everyDays(1).atHour(22).create();
  sheet_(); listDrive_();
  Logger.log('ok – log sheet: ' + SpreadsheetApp.openById(P.getProperty('LOG_ID')).getUrl());
}
function bufferTest() {
  P.deleteProperty('BUF_ORG'); P.deleteProperty('BUF_CH');
  Logger.log('org ' + org_()); Logger.log('channels ' + JSON.stringify(channels_()));
}

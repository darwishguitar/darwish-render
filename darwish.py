"""Darwish Guitar video engine (copy of the Ofek et Tal architecture, separate project).
Eran's raw clips (Drive folder, listed by the DarwishMedia Apps Script) -> vertical Shorts with the ORIGINAL music
+ one long cut per source, branded (logo, title, bottom bar, spoken end card). English only.

usage:
  python darwish.py ingest [MAX]   new Drive files -> out/   (LIST_URL env = Apps Script web app ?api=list)
  python darwish.py remix  [N]     N new Shorts from random new moments of already-processed sources
  python darwish.py test   FILE    render from a local file (no state)
"""
import os, sys, json, random, subprocess, urllib.request, hashlib, datetime, textwrap, shutil

W, H = 1080, 1920
ROOT = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.join(ROOT, 'assets')
OUT = os.path.join(ROOT, 'out'); TMP = '/tmp/dg'
STATE = os.path.join(ROOT, 'state', 'sources.json')
B = json.load(open(os.path.join(ROOT, 'brand.json'), encoding='utf-8'))
os.makedirs(OUT, exist_ok=True); os.makedirs(TMP, exist_ok=True)
LONG_MAX_MB = 45          # Apps Script fetch/YouTube blob limit is 50MB
FONTS = ['/usr/share/fonts/truetype/noto/NotoSerif-Bold.ttf', '/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf']
FONTS_SANS = ['/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf', '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf']


def font(lst):
    for f in [os.path.join(ASSETS, 'title.ttf')] + lst:
        if os.path.exists(f): return f
    raise SystemExit('no font')


SERIF, SANS = font(FONTS), font(FONTS_SANS)


def run(c):
    subprocess.run(c, check=True)


def probe(p):
    o = json.loads(subprocess.check_output(['ffprobe', '-v', 'error', '-show_streams', '-show_format', '-of', 'json', p]))
    v = next((s for s in o['streams'] if s['codec_type'] == 'video'), None)
    if not v: return None
    w, h = int(v['width']), int(v['height'])
    rot = -int((v.get('tags') or {}).get('rotate', 0) or 0)          # old tag is clockwise
    for sd in v.get('side_data_list') or []:
        if 'rotation' in sd: rot = int(float(sd['rotation']))       # display matrix (counter-clockwise)
    rot %= 360
    if rot in (90, 270): w, h = h, w
    return {'dur': float(o['format'].get('duration') or 0), 'w': w, 'h': h, 'rot': rot,
            'audio': any(s['codec_type'] == 'audio' for s in o['streams'])}


# ---------- brand assets ----------
def badge():
    """assets/logo.png (Eran's real logo) if present, else a generated gold round stamp"""
    real = os.path.join(ASSETS, 'logo.png')
    if os.path.exists(real):
        try:
            from PIL import Image
            im = Image.open(real); im.load()
            p2 = f'{TMP}/logo_rgba.png'; im.convert('RGBA').save(p2); return p2
        except Exception as e:
            print('logo.png unusable, using generated badge:', e, file=sys.stderr)
    p = f'{TMP}/badge.png'
    if os.path.exists(p): return p
    from PIL import Image, ImageDraw, ImageFont
    s = 400; im = Image.new('RGBA', (s, s), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    d.ellipse([6, 6, s - 6, s - 6], fill=(10, 10, 12, 230), outline=(232, 196, 106, 255), width=10)
    d.ellipse([34, 34, s - 34, s - 34], outline=(232, 196, 106, 160), width=3)
    f1 = ImageFont.truetype(SERIF, 58); f2 = ImageFont.truetype(SERIF, 46)
    for txt, f, y in (('DARWISH', f1, 138), ('GUITAR', f2, 214)):
        w = d.textlength(txt, font=f); d.text(((s - w) / 2, y), txt, font=f, fill=(232, 196, 106, 255))
    im.save(p); return p


def end_card(w, h, secs=4.5):
    """black/gold card + slow spoken outro (edge-tts). cached per size"""
    out = f'{TMP}/end_{w}x{h}.mp4'
    if os.path.exists(out): return out
    from PIL import Image, ImageDraw, ImageFont
    im = Image.new('RGB', (w, h), (8, 8, 10)); d = ImageDraw.Draw(im)
    k = min(w, h) / 1080
    lg = Image.open(badge()).convert('RGBA'); ls = int(420 * k); lg = lg.resize((ls, ls))
    top = int(h * (0.18 if h > w else 0.08)); im.paste(lg, ((w - ls) // 2, top), lg)
    y = top + ls + int(60 * k)
    rows = [(B['name'], SERIF, 96, (232, 196, 106)), (B['tagline'], SANS, 34, (230, 230, 230)),
            ('', SANS, 30, (0, 0, 0)), (B['cta'], SERIF, 64, (255, 255, 255)),
            ('WhatsApp ' + B['phone'], SANS, 58, (232, 196, 106)), (B['site'], SANS, 52, (255, 255, 255))]
    for txt, ff, sz, col in rows:
        f = ImageFont.truetype(ff, int(sz * k))
        if txt:
            tw = d.textlength(txt, font=f); d.text(((w - tw) / 2, y), txt, font=f, fill=col)
        y += int(sz * k * 1.55)
    png = f'{TMP}/end_{w}x{h}.png'; im.save(png)
    voice = f'{TMP}/outro.mp3'
    if not os.path.exists(voice):
        say = f"Darwish Guitar. {B['cta']}. darwish guitar dot com."
        try: run(['edge-tts', '--voice', B['voice'], '--rate=-12%', '--text', say, '--write-media', voice])
        except Exception as e: print('tts skipped', e, file=sys.stderr); voice = None
    if voice and os.path.exists(voice):
        vd = probe_audio(voice); secs = max(secs, vd + 0.8)
        a_in = ['-i', voice]; af = f'[1:a]adelay=300|300,apad,atrim=0:{secs:.2f},aformat=sample_rates=48000:channel_layouts=stereo[a]'
    else:
        a_in = ['-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=stereo']; af = f'[1:a]atrim=0:{secs:.2f}[a]'
    run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-loop', '1', '-t', f'{secs:.2f}', '-i', png] + a_in +
        ['-filter_complex', f"[0:v]fps=30,format=yuv420p,fade=t=in:d=0.5[v];{af}", '-map', '[v]', '-map', '[a]',
         '-t', f'{secs:.2f}', '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '20', '-c:a', 'aac', '-b:a', '192k', out])
    return out


def probe_audio(p):
    return float(subprocess.check_output(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', p]).decode().strip() or 0)


def txtfile(name, s):
    p = f'{TMP}/{name}.txt'; open(p, 'w', encoding='utf-8').write(s); return p


def esc(p):
    return p.replace('\\', '/').replace(':', '\\:')


# ---------- renders ----------
def body(src, info, start, dur, w, h, title, dst):
    """one branded segment with the original audio"""
    lg = badge(); k = min(w, h) / 1080
    lines = textwrap.wrap(title, 22 if h > w else 30)
    fs = int((66 if h > w else 54) * k); ty = int(300 * k)
    turn = {90: 'transpose=2,', 270: 'transpose=1,', 180: 'hflip,vflip,'}.get(info.get('rot', 0), '')
    b1 = txtfile('b1', f"{B['name']}  ·  {B['site']}"); b2 = txtfile('b2', f"{B['cta']}  ·  WhatsApp {B['phone']}")
    fade = f"alpha='if(lt(t,0.4),t/0.4,if(lt(t,5.6),1,max(0,(6.2-t)/0.6)))'"
    tdraw = ''.join(f"drawtext=fontfile='{esc(SERIF)}':textfile='{esc(txtfile('t%d' % i, ln))}':fontsize={fs}:fontcolor=white:"
                    f"x=(w-text_w)/2:y={ty + i * int(fs * 1.35)}:box=1:boxcolor=black@0.45:boxborderw={int(22 * k)}:{fade}," for i, ln in enumerate(lines))
    vf = (f"[0:v]{turn}setsar=1,fps=30,split[a][b];"
          f"[a]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},boxblur=28:2,eq=brightness=-0.2[bg];"
          f"[b]scale={w}:{h}:force_original_aspect_ratio=decrease,eq=contrast=1.05:saturation=1.12[fg];"
          f"[bg][fg]overlay=(W-w)/2:(H-h)/2[v1];[1:v]scale={int(190 * k)}:-1[lg];[v1][lg]overlay=W-w-{int(40 * k)}:{int(60 * k)}[v2];"
          f"[v2]{tdraw}"
          f"drawbox=x=0:y=ih-{int(250 * k)}:w=iw:h={int(150 * k)}:color=black@0.55:t=fill,"
          f"drawtext=fontfile='{esc(SERIF)}':textfile='{esc(b1)}':fontsize={int(46 * k)}:fontcolor={B['gold']}:x=(w-text_w)/2:y=h-{int(232 * k)},"
          f"drawtext=fontfile='{esc(SANS)}':textfile='{esc(b2)}':fontsize={int(36 * k)}:fontcolor=white:x=(w-text_w)/2:y=h-{int(160 * k)},"
          f"fade=t=in:d=0.5,format=yuv420p[v]")
    if info['audio']:
        a_in = []; af = (f"[0:a]aformat=sample_rates=48000:channel_layouts=stereo,loudnorm=I=-14:TP=-1.5:LRA=11,"
                         f"afade=t=in:d=0.6,afade=t=out:st={max(0, dur - 1.6):.2f}:d=1.6[a]")
    else:
        a_in = ['-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=stereo']; af = f'[2:a]atrim=0:{dur:.2f}[a]'
    run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-noautorotate', '-ss', f'{start:.2f}', '-t', f'{dur:.2f}', '-i', src, '-i', lg] + a_in +
        ['-filter_complex', vf + ';' + af, '-map', '[v]', '-map', '[a]', '-t', f'{dur:.2f}',
         '-c:v', 'libx264', '-preset', 'medium', '-crf', '21', '-c:a', 'aac', '-b:a', '192k', '-ar', '48000', dst])


def finish(parts, dst, vkbps=None):
    """concat body + end card, final encode (faststart)"""
    n = len(parts); ins = sum((['-i', p] for p in parts), [])
    i0 = probe(parts[0]); W, H = i0['w'], i0['h']   # 4.12: every part is fitted to the first one's size (a size mismatch made concat fail)
    fc = ''.join(f'[{i}:v]scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=30,format=yuv420p[v{i}];[{i}:a]aformat=sample_rates=48000:channel_layouts=stereo[a{i}];' for i in range(n))
    fc += ''.join(f'[v{i}][a{i}]' for i in range(n)) + f'concat=n={n}:v=1:a=1[v][a]'
    rate = ['-crf', '22', '-maxrate', '8M', '-bufsize', '16M'] if not vkbps else ['-b:v', f'{vkbps}k', '-maxrate', f'{int(vkbps * 1.3)}k', '-bufsize', f'{vkbps * 2}k']
    run(['ffmpeg', '-nostdin', '-v', 'error', '-y'] + ins + ['-filter_complex', fc, '-map', '[v]', '-map', '[a]',
         '-c:v', 'libx264', '-preset', 'medium'] + rate + ['-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '192k', '-movflags', '+faststart', dst])


def caption(title, rnd):
    tags = ' '.join(B['tags'][:6] + rnd.sample(B['tags'][6:], 6))
    return (f"{title} 🎸\n\n{rnd.choice(B['captions'])}\n{B['cta']} → {B['site']}\nWhatsApp {B['phone']}\n\n{tags}")


def short(src, info, start, dur, jid, title, rnd, meta):
    seg = f'{TMP}/seg.mp4'; body(src, info, start, dur, W, H, title, seg)
    finish([seg, end_card(W, H)], os.path.join(OUT, jid + '.mp4'))
    meta.update({'id': jid, 'kind': 'short', 'lang': 'en', 'title': title, 'caption': caption(title, rnd),
                 'start': round(start, 1), 'dur': round(dur, 1)})
    json.dump(meta, open(os.path.join(OUT, jid + '.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(jid)


def long_cut(src, info, jid, title, rnd, meta):
    """full performance, original orientation, size-capped for the YouTube upload"""
    d = min(info['dur'], 15 * 60); land = info['w'] >= info['h']
    w, h = ((1920, 1080) if land else (1080, 1920)) if max(info['w'], info['h']) >= 1600 else ((1280, 720) if land else (720, 1280))
    end = end_card(w, h); tot = d + probe_audio(end)
    vk = int(min(6000, LONG_MAX_MB * 8 * 1000 / tot - 200))
    if vk < 700: print('long too long for 45MB, skipped', jid, file=sys.stderr); return
    seg = f'{TMP}/lseg.mp4'; body(src, info, 0, d, w, h, title, seg)
    dst = os.path.join(OUT, jid + '.mp4'); finish([seg, end], dst, vk)
    mb = os.path.getsize(dst) / 1e6
    if mb > 48: os.remove(dst); print('long over size', jid, mb, file=sys.stderr); return
    meta.update({'id': jid, 'kind': 'long', 'lang': 'en', 'title': title, 'caption': caption(title, rnd), 'dur': round(tot, 1), 'mb': round(mb, 1)})
    json.dump(meta, open(os.path.join(OUT, jid + '.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(jid)


def windows(dur, n, rnd, used=()):
    """n windows of 30–45s spread over the clip, avoiding starts already used (±12s)"""
    if dur < 8: return []
    if dur <= 48: return [(0.0, dur)]
    res = []
    for i in range(n * 6):
        L = rnd.uniform(30, 45); s = rnd.uniform(1.5, max(1.6, dur - L - 1))
        if all(abs(s - u) > 12 for u in list(used) + [r[0] for r in res]): res.append((s, L))
        if len(res) == n: break
    return sorted(res)


# ---------- Drive ----------
def drive_list():
    url = os.environ.get('LIST_URL', '').strip()
    if not url: raise SystemExit('LIST_URL is not set (repo Settings › Variables)')
    return json.loads(urllib.request.urlopen(url, timeout=90).read().decode())['files']


def download(fid, dst):
    u = f'https://drive.usercontent.google.com/download?id={fid}&export=download&confirm=t'
    with urllib.request.urlopen(u, timeout=600) as r, open(dst, 'wb') as f: shutil.copyfileobj(r, f, 1 << 20)
    return dst


def load():
    return json.load(open(STATE)) if os.path.exists(STATE) else {}


def save(st):
    json.dump(st, open(STATE, 'w'), indent=1, ensure_ascii=False)


def jid_for(fid, tag):
    return 'dg' + datetime.date.today().strftime('%y%m%d') + hashlib.md5(fid.encode()).hexdigest()[:4] + tag


def process(fid, name, path, st, rnd, new=True):
    info = probe(path)
    if not info or info['dur'] < 8: st[fid] = {'name': name, 'status': 'skip'}; return
    e = st.setdefault(fid, {'name': name, 'status': 'ok', 'dur': round(info['dur'], 1), 'used': [], 'n': 0})
    n = max(1, min(6, int(info['dur'] // 40))) if new else 1
    for s, L in windows(info['dur'], n, rnd, e['used']):
        e['n'] += 1; jid = jid_for(fid, 's%d' % e['n'])
        short(path, info, s, L, jid, B['titles'][(e['n'] + len(st)) % len(B['titles'])], rnd, {'source': name})
        e['used'].append(round(s, 1))
    if new and info['dur'] >= 60:
        long_cut(path, info, jid_for(fid, 'L'), rnd.choice(B['titles']), rnd, {'source': name})


def ingest(mx):
    st = load(); seen = {(v.get('name'), v.get('size')) for v in st.values()}; files = []
    for f in drive_list():          # skip duplicates (same name + size uploaded twice)
        if f['id'] in st or (f['name'], f.get('size')) in seen: continue
        seen.add((f['name'], f.get('size'))); files.append(f)
    print(len(files), 'new files', file=sys.stderr)
    for f in files[:mx]:
        rnd = random.Random(f['id']); p = f'{TMP}/src.mp4'
        try:
            download(f['id'], p); process(f['id'], f['name'], p, st, rnd); st[f['id']]['size'] = f.get('size')
        except Exception as e:
            print('FAIL', f['name'], e, file=sys.stderr)
            st[f['id']] = {'name': f['name'], 'status': 'fail', 'err': str(e)[:200], 'tries': st.get(f['id'], {}).get('tries', 0) + 1}
        finally:
            save(st)
            if os.path.exists(p): os.remove(p)
    # a failed file gets up to 3 retries
    for k, v in list(st.items()):
        if v.get('status') == 'fail' and v.get('tries', 0) < 3: del st[k]
    save(st)


def remix(n):
    st = load(); ok = [k for k, v in st.items() if v.get('status') == 'ok']
    if not ok: print('library empty'); return
    rnd = random.Random(datetime.date.today().toordinal())
    for fid in rnd.sample(ok, min(n, len(ok))) if len(ok) >= n else [rnd.choice(ok) for _ in range(n)]:
        p = f'{TMP}/src.mp4'
        try: download(fid, p); process(fid, st[fid]['name'], p, st, rnd, new=False)
        except Exception as e: print('remix FAIL', fid, e, file=sys.stderr)
        finally:
            save(st)
            if os.path.exists(p): os.remove(p)


if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'ingest'
    if cmd == 'ingest': ingest(int(sys.argv[2]) if len(sys.argv) > 2 else 3)
    elif cmd == 'remix': remix(int(sys.argv[2]) if len(sys.argv) > 2 else 2)
    elif cmd == 'test':
        st = {}; process('local-test', os.path.basename(sys.argv[2]), sys.argv[2], st, random.Random(1)); print(json.dumps(st))

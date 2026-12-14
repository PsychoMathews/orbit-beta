"""O que está tocando no Mac (Spotify, Música, YouTube no navegador, qualquer player) e os controles dele.

Usa o "Tocando agora" do macOS (MediaRemote), o mesmo da Central de Controle. Desde o macOS 15.4 só programas da
Apple podem ler isso, então a leitura passa pelo osascript (que é da Apple) rodando um script JXA. Cada chamada
leva ~0,1 s. O macOS só informa um player por vez (o que tocou por último), então a lista de sessões tem um item.
A capa não vem por esse caminho.
"""
import json
import logging
import subprocess
import time

log = logging.getLogger("friday.mac_media")

_JXA = r"""
ObjC.import('Foundation');
function run(argv) {
  $.NSBundle.bundleWithPath('/System/Library/PrivateFrameworks/MediaRemote.framework').load;
  const R = $.NSClassFromString('MRNowPlayingRequest');
  const out = { ok: true };
  if (argv[0] === 'cmd') {
    ObjC.bindFunction('MRMediaRemoteSendCommand', ['bool', ['int', 'id']]);
    out.ok = !!$.MRMediaRemoteSendCommand(parseInt(argv[1], 10), $());
    delay(0.35);
  } else if (argv[0] === 'seek') {
    ObjC.bindFunction('MRMediaRemoteSetElapsedTime', ['void', ['double']]);
    $.MRMediaRemoteSetElapsedTime(parseFloat(argv[1]));
    delay(0.35);
  }
  try { out.playing = !!R.localIsPlaying; } catch (e) { out.playing = false; }
  try {
    const c = R.localNowPlayingPlayerPath.client;
    out.id = ObjC.unwrap(c.bundleIdentifier); out.app = ObjC.unwrap(c.displayName);
  } catch (e) {}
  try {
    const info = R.localNowPlayingItem.nowPlayingInfo;
    const get = (k) => { const v = info.objectForKey('kMRMediaRemoteNowPlayingInfo' + k); return v.isNil() ? null : v; };
    for (const k of ['Title', 'Artist', 'Album', 'Duration', 'ElapsedTime', 'PlaybackRate']) {
      const v = get(k); out[k] = v ? ObjC.unwrap(v) : null;
    }
    const ts = get('Timestamp'); out.Timestamp = ts ? ts.timeIntervalSince1970 : null;
  } catch (e) {}
  return JSON.stringify(out);
}
"""

# Comandos do MediaRemote
_CMD = {"play": 0, "pause": 1, "play_pause": 2, "next": 4, "previous": 5}
_EMPTY = {"title": None, "playing": False, "sessions": []}


def _jxa(*args: str) -> dict:
    out = subprocess.run(["/usr/bin/osascript", "-l", "JavaScript", "-e", _JXA, *args],
                         capture_output=True, text=True, timeout=5)
    return json.loads(out.stdout.strip() or "{}")


def _item(d: dict) -> dict:
    if not d.get("Title"):
        return dict(_EMPTY)
    playing = bool(d.get("playing"))
    duration = float(d.get("Duration") or 0)
    pos, ts = float(d.get("ElapsedTime") or 0), d.get("Timestamp")
    if playing and ts:  # a posição é a do instante em que o player avisou; soma o que passou desde então
        pos += max(0.0, time.time() - float(ts)) * float(d.get("PlaybackRate") or 1)
    if duration:
        pos = min(pos, duration)
    item = {
        "id": d.get("id") or "mac", "title": d["Title"], "artist": d.get("Artist") or "", "album": d.get("Album") or "",
        "app": d.get("app") or "", "playing": playing, "status": 4 if playing else 5,
        "position": pos, "duration": duration, "updated": time.time(),
        "can": {"next": True, "previous": True, "pause": True, "seek": bool(duration)},
        "art": None,
    }
    return {**item, "sessions": [item]}


def now_playing() -> dict:
    try:
        return _item(_jxa("info"))
    except Exception:
        log.debug("Mídia indisponível", exc_info=True)
        return {"title": None, "playing": False}


def control(action: str, seconds: float = 10, sid: str | None = None) -> bool:
    """play_pause, next, previous, seek_forward, seek_back, seek_to. sid é ignorado: o macOS só expõe um player."""
    try:
        if action in _CMD:
            return bool(_jxa("cmd", str(_CMD[action])).get("ok"))
        if action in ("seek_forward", "seek_back", "seek_to"):
            now = _item(_jxa("info"))
            if not now.get("title"):
                return False
            target = seconds if action == "seek_to" else now["position"] + (seconds if action == "seek_forward" else -seconds)
            _jxa("seek", str(max(0.0, min(target, now["duration"] or target))))
            return True
    except Exception:
        log.debug("Controle de mídia falhou", exc_info=True)
    return False

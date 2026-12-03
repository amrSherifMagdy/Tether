#!/usr/bin/env python3
"""Per-user Instinct controller for Tether on Supabase (no browser UI).

Commands:
  lk.py setup [--signup] [--email EMAIL] [--url URL] [--key KEY] [--name NAME]
  lk.py pair [--name NAME]
  lk.py send '<action json>' [--wait SECS]
  lk.py cmd '<command_key>' [args_json]
  lk.py frame
  lk.py status
"""
import base64
import getpass
import hashlib
import http.client
import json
import os
import socket
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from cryptography.hazmat.primitives import serialization as _S
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
DEFAULT_URL = 'https://' + 'ymtahnystphyeoqggqko' + '.supabase.co'
DEFAULT_KEY = 'sb_publishable_nMT4XsdfthMBja2WMCVckA_ng6uf1pq'
BASE_DIR = os.path.expanduser('~/.lk')
PROFILES_DIR = os.path.join(BASE_DIR, 'profiles')
ACTIVE_FILE = os.path.join(BASE_DIR, 'active_profile')
_conn = None


def _ensure_dir(path, mode=0o700):
  os.makedirs(path, mode=mode, exist_ok=True)
  os.chmod(path, mode)


def _write_secure(path, data, mode=0o600):
  _ensure_dir(os.path.dirname(path), 0o700)
  raw = data.encode('utf-8') if isinstance(data, str) else data
  fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
  try:
    os.write(fd, raw)
  finally:
    os.close(fd)
  os.chmod(path, mode)


def profile_id_for(url, email):
  identity = f"{url.rstrip('/')}|{email.strip().lower()}"
  return hashlib.sha256(identity.encode('utf-8')).hexdigest()[:16]


def get_active_profile():
  env_p = os.environ.get('LK_PROFILE', '').strip()
  if env_p:
    return env_p
  if os.path.exists(ACTIVE_FILE):
    with open(ACTIVE_FILE, 'r', encoding='utf-8') as f:
      val = f.read().strip()
      if val:
        return val
  email = _read_env_email()
  url = os.environ.get('LK_SUPABASE_URL', DEFAULT_URL).rstrip('/')
  if email:
    return profile_id_for(url, email)
  return 'default'


def profile_dir(name=None):
  _ensure_dir(BASE_DIR, 0o700)
  _ensure_dir(PROFILES_DIR, 0o700)
  d = os.path.join(PROFILES_DIR, name or get_active_profile())
  _ensure_dir(d, 0o700)
  return d


def cfg_path(name=None):
  return os.path.join(profile_dir(name), 'config.json')


def tok_path(name=None):
  return os.path.join(profile_dir(name), 'token.json')


def key_path(name=None):
  return os.environ.get('LK_KEY_FILE') or os.path.join(profile_dir(name), 'controller.seed')


def frame_path(name=None):
  return os.path.join(profile_dir(name), 'frame.jpg')


def load_cfg(name=None):
  p = cfg_path(name)
  if os.path.exists(p):
    with open(p, 'r', encoding='utf-8') as f:
      return json.load(f)
  return {}


def save_cfg(cfg, name=None):
  _write_secure(cfg_path(name), json.dumps(cfg, indent=2) + '\n', 0o600)


def _read_env_email():
  if os.environ.get('LK_EMAIL'):
    return os.environ['LK_EMAIL'].strip()
  uf = os.environ.get('LK_USER_FILE')
  if uf and os.path.exists(uf):
    with open(uf, 'r', encoding='utf-8') as f:
      return f.read().strip()
  return ''


def _read_env_password():
  if os.environ.get('LK_PASSWORD'):
    return os.environ['LK_PASSWORD'].strip()
  pf = os.environ.get('LK_PASS_FILE')
  if pf and os.path.exists(pf):
    with open(pf, 'r', encoding='utf-8') as f:
      return f.read().strip()
  return ''


def _supabase_cfg():
  cfg = load_cfg()
  url = (os.environ.get('LK_SUPABASE_URL') or cfg.get('url') or DEFAULT_URL).rstrip('/')
  key = os.environ.get('LK_SUPABASE_KEY') or cfg.get('key') or DEFAULT_KEY
  return url, key
  

def _get_conn(url):
  global _conn
  host = urllib.parse.urlparse(url).netloc
  if _conn is None:
    _conn = http.client.HTTPSConnection(host, timeout=15)
  return _conn


def req(path, method='GET', body=None, token=None, extra_headers=None):
  url, key = _supabase_cfg()
  headers = {'apikey': key, 'Content-Type': 'application/json'}
  if token:
    headers['Authorization'] = f'Bearer {token}'
  if extra_headers:
    headers.update(extra_headers)
  raw = json.dumps(body).encode('utf-8') if body is not None else None
  for attempt in range(2):
    try:
      c = _get_conn(url)
      c.request(method, path, body=raw, headers=headers)
      r = c.getresponse()
      data = r.read().decode('utf-8')
      if r.status >= 400:
        raise RuntimeError(f'HTTP {r.status}: {data}')
      return json.loads(data) if data.strip() else {}
    except (http.client.HTTPException, OSError):
      global _conn
      _conn = None
      if attempt == 1:
        raise


def load_tok(name=None):
  p = tok_path(name)
  if os.path.exists(p):
    with open(p, 'r', encoding='utf-8') as f:
      return json.load(f)
  return None


def save_tok(res, name=None):
  tok = {
      'access_token': res['access_token'],
      'refresh_token': res.get('refresh_token', ''),
      'user_id': (res.get('user') or {}).get('id', ''),
      'email': (res.get('user') or {}).get('email', ''),
      'expires_at': time.time() + int(res.get('expires_in', 3600)) - 60,
  }
  _write_secure(tok_path(name), json.dumps(tok, indent=2) + '\n', 0o600)
  return tok


def login(email=None, password=None, profile_name=None):
  cfg = load_cfg(profile_name)
  email = email or cfg.get('email') or _read_env_email()
  password = password or _read_env_password()
  if not email:
    email = input('Email: ').strip()
  if not password:
    password = getpass.getpass('Password: ')
  res = req('/auth/v1/token?grant_type=password', 'POST', {'email': email, 'password': password})
  return save_tok(res, profile_name)


def signup(email, password, profile_name=None):
  res = req('/auth/v1/signup', 'POST', {'email': email, 'password': password})
  if 'access_token' in res:
    return save_tok(res, profile_name)
  return res


def refresh(tok, profile_name=None):
  if not tok.get('refresh_token'):
    return login(profile_name=profile_name)
  try:
    res = req('/auth/v1/token?grant_type=refresh_token', 'POST', {'refresh_token': tok['refresh_token']})
    return save_tok(res, profile_name)
  except Exception:
    return login(profile_name=profile_name)


def auth_token(profile_name=None):
  tok = load_tok(profile_name)
  if not tok:
    tok = login(profile_name=profile_name)
  elif time.time() >= tok.get('expires_at', 0):
    tok = refresh(tok, profile_name=profile_name)
  return tok['access_token'], tok


def ensure_key(profile_name=None):
  kp = key_path(profile_name)
  if os.path.exists(kp):
    with open(kp, 'rb') as f:
      seed = f.read()
    priv = Ed25519PrivateKey.from_private_bytes(seed)
  else:
    priv = Ed25519PrivateKey.generate()
    seed = priv.private_bytes(_S.Encoding.Raw, _S.PrivateFormat.Raw, _S.NoEncryption())
    _write_secure(kp, seed, 0o600)
  pub = priv.public_key().public_bytes(_S.Encoding.Raw, _S.PublicFormat.Raw)
  return priv, base64.b64encode(pub).decode('ascii')


def key_fingerprint(pub_b64_str):
  raw = base64.b64decode(pub_b64_str)
  return hashlib.sha256(raw).hexdigest()[:12]

def default_controller_name():
  return f'Instinct ({getpass.getuser()}@{socket.gethostname()})'


def _utc_iso():
  return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())


def active_session(t):
  rows = req('/rest/v1/sessions?status=eq.active&order=started_at.desc&limit=1', token=t)
  if not rows:
    raise RuntimeError('No active session found. Start a session in Tether first.')
  return rows[0]


def _resolve_controller_id(t, pub_b64):
  cfg = load_cfg()
  if cfg.get('controller_id'):
    return cfg['controller_id']
  q = urllib.parse.quote(pub_b64, safe='')
  rows = req(f'/rest/v1/controllers?public_key=eq.{q}&select=id&limit=1', token=t)
  if rows:
    cfg['controller_id'] = rows[0]['id']
    save_cfg(cfg)
    return rows[0]['id']
  return None


def download_frame(t, sess):
  url, key = _supabase_cfg()
  obj_path = sess.get('last_frame_path') or f"{sess['user_id']}/{sess['id']}/latest.jpg"
  req_url = f"{url}/storage/v1/object/frames/{obj_path.lstrip('/')}"
  r = urllib.request.Request(req_url, headers={'apikey': key, 'Authorization': f'Bearer {t}'})
  with urllib.request.urlopen(r, timeout=15) as resp:
    data = resp.read()
  out = frame_path()
  _write_secure(out, data, 0o600)
  return out


def cmd_setup(args):
  url = (args.url or os.environ.get('LK_SUPABASE_URL') or DEFAULT_URL).rstrip('/')
  key = args.key or os.environ.get('LK_SUPABASE_KEY') or DEFAULT_KEY
  email = (args.email or _read_env_email() or input('Email: ')).strip()
  name = args.name or default_controller_name()
  pid = profile_id_for(url, email)
  _ensure_dir(BASE_DIR, 0o700)
  _write_secure(ACTIVE_FILE, pid + '\n', 0o600)
  save_cfg({'url': url, 'key': key, 'email': email, 'name': name}, pid)
  password = _read_env_password() or getpass.getpass('Password: ')
  if args.signup:
    res = signup(email, password, profile_name=pid)
    if 'access_token' not in res:
      print(json.dumps({'profile': pid, 'signup': res}, indent=2))
      return
  else:
    login(email=email, password=password, profile_name=pid)
  _, pub_b64 = ensure_key(pid)
  print(json.dumps({
      'profile': pid,
      'profile_dir': profile_dir(pid),
      'email': email,
      'name': name,
      'fingerprint': key_fingerprint(pub_b64),
  }, indent=2))


def cmd_pair(args):
  t, tok = auth_token()
  _, pub_b64 = ensure_key()
  cfg = load_cfg()
  name = args.name or cfg.get('name') or default_controller_name()
  q = urllib.parse.quote(pub_b64, safe='')
  existing = req(f'/rest/v1/controllers?public_key=eq.{q}&select=id,name,agent_type&limit=1', token=t)
  if existing:
    cid = existing[0]['id']
    req(
        f'/rest/v1/controllers?id=eq.{cid}',
        'PATCH',
        {'name': name, 'agent_type': 'instinct', 'last_seen_at': _utc_iso()},
        token=t,
    )
  else:
    rows = req(
        '/rest/v1/controllers',
        'POST',
        {
            'user_id': tok.get('user_id'),
            'name': name,
            'public_key': pub_b64,
            'agent_type': 'instinct',
            'last_seen_at': _utc_iso(),
        },
        token=t,
        extra_headers={'Prefer': 'return=representation'},
    )
    cid = rows[0]['id']
  cfg['name'] = name
  cfg['controller_id'] = cid
  save_cfg(cfg)
  print(json.dumps({
      'controller_id': cid,
      'name': name,
      'agent_type': 'instinct',
      'fingerprint': key_fingerprint(pub_b64),
  }, indent=2))


def cmd_send(args):
  t, _ = auth_token()
  sess = active_session(t)
  priv, pub_b64 = ensure_key()
  cid = _resolve_controller_id(t, pub_b64)
  action_obj = json.loads(args.action)
  aid = str(uuid.uuid4())
  ts = _utc_iso()
  payload_str = json.dumps(action_obj, separators=(',', ':'), sort_keys=True)
  msg = f"{aid}|{sess['id']}|{ts}|{payload_str}".encode('utf-8')
  sig = base64.b64encode(priv.sign(msg)).decode('ascii')
  body = {
      'id': aid,
      'session_id': sess['id'],
      'user_id': sess['user_id'],
      'payload': action_obj,
      'sig': sig,
      'sig_ts': ts,
  }
  if cid:
    body['controller_id'] = cid
  req('/rest/v1/actions', 'POST', body, token=t)
  if cid:
    try:
      req(f'/rest/v1/controllers?id=eq.{cid}', 'PATCH', {'last_seen_at': _utc_iso()}, token=t)
    except Exception:
      pass
  deadline = time.time() + args.wait
  row = None
  while time.time() < deadline:
    rows = req(f'/rest/v1/actions?id=eq.{aid}&limit=1', token=t)
    if rows and rows[0].get('status') != 'pending':
      row = rows[0]
      break
    time.sleep(0.5)
  out_frame = None
  try:
    out_frame = download_frame(t, sess)
  except Exception:
    pass
  print(json.dumps({'action': row or {'id': aid, 'status': 'pending'}, 'frame': out_frame}, indent=2))


def cmd_cmd(args):
  t, _ = auth_token()
  sess = active_session(t)
  priv, pub_b64 = ensure_key()
  cid = _resolve_controller_id(t, pub_b64)
  cmd_args = json.loads(args.args) if args.args else []
  cmd_id = str(uuid.uuid4())
  ts = _utc_iso()
  args_str = json.dumps(cmd_args, separators=(',', ':'), sort_keys=True)
  msg = f"{cmd_id}|{sess['id']}|{ts}|{args.command_key}|{args_str}".encode('utf-8')
  sig = base64.b64encode(priv.sign(msg)).decode('ascii')
  body = {
      'id': cmd_id,
      'session_id': sess['id'],
      'user_id': sess['user_id'],
      'command_key': args.command_key,
      'args': cmd_args,
      'sig': sig,
      'sig_ts': ts,
  }
  if cid:
    body['controller_id'] = cid
  rows = req('/rest/v1/commands', 'POST', body, token=t, extra_headers={'Prefer': 'return=representation'})
  print(json.dumps(rows[0] if rows else body, indent=2))


def cmd_frame(_args):
  t, _ = auth_token()
  sess = active_session(t)
  print(download_frame(t, sess))


def cmd_status(_args):
  t, tok = auth_token()
  sess = req('/rest/v1/sessions?status=eq.active&order=started_at.desc&limit=1', token=t)
  ctrls = req('/rest/v1/controllers?select=id,name,agent_type,last_seen_at&order=created_at.desc', token=t)
  print(json.dumps({
      'profile': get_active_profile(),
      'profile_dir': profile_dir(),
      'user': tok.get('email') or tok.get('user_id'),
      'active_session': sess[0] if sess else None,
      'controllers': ctrls,
  }, indent=2))


def main():
  import argparse
  p = argparse.ArgumentParser(description='Tether per-user Instinct controller')
  sub = p.add_subparsers(dest='cmd', required=True)

  s = sub.add_parser('setup', help='Configure isolated profile and sign in or sign up')
  s.add_argument('--signup', action='store_true', help='Create a new account')
  s.add_argument('--email', help='Account email')
  s.add_argument('--url', help='Supabase URL')
  s.add_argument('--key', help='Supabase publishable/anon key')
  s.add_argument('--name', help='Controller display name')

  pr = sub.add_parser('pair', help='Register this Instinct controller')
  pr.add_argument('--name', help='Controller display name')

  sn = sub.add_parser('send', help='Send an Ed25519-signed action')
  sn.add_argument('action', help='JSON action payload')
  sn.add_argument('--wait', type=float, default=10.0, help='Seconds to wait for result')

  cm = sub.add_parser('cmd', help='Send an Ed25519-signed command')
  cm.add_argument('command_key', help='Allowlisted command key')
  cm.add_argument('args', nargs='?', help='JSON array of arguments')

  sub.add_parser('frame', help='Download latest frame into profile directory')
  sub.add_parser('status', help='Show profile, active session, and controllers')

  args = p.parse_args()
  {
      'setup': cmd_setup,
      'pair': cmd_pair,
      'send': cmd_send,
      'cmd': cmd_cmd,
      'frame': cmd_frame,
      'status': cmd_status,
  }[args.cmd](args)


if __name__ == '__main__':
  main()
  

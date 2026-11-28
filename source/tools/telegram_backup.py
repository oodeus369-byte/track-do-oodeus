#!/usr/bin/env python3
# Backup do projeto para o Telegram (Bot API) — somente biblioteca padrão.
# Variáveis: TG_BOT_TOKEN, TG_CHAT_ID; opcional TG_CHUNK_MB (padrão 20).
# Uso:
#   python tools/telegram_backup.py --dry-run          # monta ZIP/partes, não envia
#   python tools/telegram_backup.py                    # monta, divide e envia
#   python tools/telegram_backup.py --restore <manifest.json>  # baixa e reúne as partes
import os
import sys
import json
import time
import uuid
import zipfile
import datetime
import urllib.request
from pathlib import Path

BASE = Path(r'C:\Users\maest\OneDrive\Documentos\Projeto Padrão')
OUT = Path(r'C:\Users\maest\Backups\telegram-upload')
EXCLUDE_DIRS = {'node_modules', '__pycache__', '.cache'}
SOURCES = [
    ('projeto', BASE / 'track-oodeus-recon'),
    ('auditoria', BASE / 'auditoria-track'),
    ('release', BASE / 'track-do-odeus-release'),
    ('resgate', Path(r'C:\Users\maest\Backups\track-resgate-2026-11-26')),
]
CHUNK = int(os.environ.get('TG_CHUNK_MB', '20')) * 1024 * 1024


def criar_zip(dest):
    total = 0
    with zipfile.ZipFile(dest, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for nome, raiz in SOURCES:
            if not raiz.exists():
                continue
            for path in raiz.rglob('*'):
                if not path.is_file():
                    continue
                rel = path.relative_to(raiz)
                if any(part in EXCLUDE_DIRS for part in rel.parts):
                    continue
                z.write(path, Path(nome) / rel)
                total += path.stat().st_size
    return total


def dividir(zip_path):
    partes = []
    data = zip_path.read_bytes()
    for i in range(0, len(data), CHUNK):
        n = len(partes) + 1
        p = OUT / (zip_path.name + ('.%02d' % n))
        p.write_bytes(data[i:i + CHUNK])
        partes.append(p)
    return partes


def enviar_stream(token, chat_id, arquivo, legenda):
    boundary = '----TrackBackupBoundary' + uuid.uuid4().hex
    head = (
        ('--' + boundary + '\r\nContent-Disposition: form-data; name="chat_id"\r\n\r\n' + str(chat_id) + '\r\n' +
         '--' + boundary + '\r\nContent-Disposition: form-data; name="caption"\r\n\r\n' + legenda + '\r\n' +
         '--' + boundary + '\r\nContent-Disposition: form-data; name="document"; filename="' + arquivo.name + '"\r\n' +
         'Content-Type: application/octet-stream\r\n\r\n').encode('utf-8')
    )
    tail = ('\r\n--' + boundary + '--\r\n').encode('utf-8')

    class Reader:
        def __init__(self):
            self.parts = [head]
            self.f = open(arquivo, 'rb')
            self.done = False
        def read(self, n=-1):
            if self.parts:
                return self.parts.pop(0)
            if self.done:
                return b''
            data = self.f.read(1024 * 1024)
            if not data:
                self.done = True
                self.f.close()
                return tail
            return data
        def __len__(self):
            return len(head) + arquivo.stat().st_size + len(tail)

    r = Reader()
    req = urllib.request.Request(
        'https://api.telegram.org/bot' + token + '/sendDocument',
        data=r,
        headers={'Content-Type': 'multipart/form-data; boundary=' + boundary,
                 'Content-Length': str(len(r))},
    )
    with urllib.request.urlopen(req, timeout=300) as resp:
        return json.loads(resp.read().decode('utf-8'))


def enviar_com_retry(token, chat, arquivo, legenda):
    for tentativa in range(3):
        try:
            out = enviar_stream(token, chat, arquivo, legenda)
            if out.get('ok'):
                return out['result']['document']['file_id']
        except Exception as e:
            print('  tentativa %d falhou: %s' % (tentativa + 1, str(e)[:140]))
            time.sleep(4)
    return None


def restaurar(manifest_path):
    token = os.environ.get('TG_BOT_TOKEN', '')
    if not token:
        print('ERRO: TG_BOT_TOKEN não definido')
        return 1
    man = json.loads(Path(manifest_path).read_text(encoding='utf-8'))
    OUT.mkdir(parents=True, exist_ok=True)
    buf = bytearray()
    for parte in man['parts']:
        fid = parte['file_id']
        info = json.loads(urllib.request.urlopen(
            'https://api.telegram.org/bot' + token + '/getFile?file_id=' + fid, timeout=60).read().decode())
        fp = info['result']['file_path']
        dest = OUT / parte['name']
        with urllib.request.urlopen('https://api.telegram.org/file/bot' + token + '/' + fp, timeout=300) as resp, open(dest, 'wb') as f:
            while True:
                chunk = resp.read(1024 * 1024)
                if not chunk:
                    break
                f.write(chunk)
        buf.extend(dest.read_bytes())
        print('baixada: ' + parte['name'])
    final = OUT / man['zip']
    final.write_bytes(buf)
    print('RESTAURADO: %s (%.1f MB)' % (final, len(buf) / 1048576))
    return 0


def main():
    if '--restore' in sys.argv:
        i = sys.argv.index('--restore')
        return restaurar(sys.argv[i + 1])
    dry = '--dry-run' in sys.argv
    OUT.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now().strftime('%Y%m%d-%H%M%S')
    zip_name = 'track-backup-' + stamp + '.zip'
    zip_path = OUT / zip_name
    t0 = time.time()
    origem = criar_zip(zip_path)
    partes = dividir(zip_path)
    print('ZIP %s | origem %.1f MB | comprimido %.1f MB | %d partes de %d MB | %.1fs' % (
        zip_name, origem / 1048576, zip_path.stat().st_size / 1048576, len(partes), CHUNK // 1048576, time.time() - t0))
    if dry:
        print('dry-run: nada foi enviado')
        return 0
    token = os.environ.get('TG_BOT_TOKEN', '')
    chat = os.environ.get('TG_CHAT_ID', '')
    if not token or not chat:
        print('ERRO: defina TG_BOT_TOKEN e TG_CHAT_ID')
        return 1
    enviados = []
    for i, p in enumerate(partes, 1):
        fid = enviar_com_retry(token, chat, p, 'Backup Track %s - parte %d/%d' % (stamp, i, len(partes)))
        if not fid:
            print('FALHA na parte %d' % i)
            return 1
        enviados.append({'name': p.name, 'file_id': fid})
        print('  parte %d/%d enviada' % (i, len(partes)))
    manifest = {'stamp': stamp, 'zip': zip_name, 'size': zip_path.stat().st_size, 'parts': enviados}
    mpath = OUT / (zip_name + '.manifest.json')
    mpath.write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    fid_m = enviar_com_retry(token, chat, mpath, 'Backup Track %s - MANIFESTO (use --restore)' % stamp)
    print('ENVIADO: %d partes + manifesto=%s' % (len(enviados), bool(fid_m)))
    with open(OUT / 'backup-log.txt', 'a', encoding='utf-8') as log:
        log.write('%s | %s | %.1f MB | %d partes | ok\n' % (
            stamp, zip_name, zip_path.stat().st_size / 1048576, len(partes)))
    # mantém só os 2 backups mais recentes em disco
    antigos = sorted(OUT.glob('track-backup-*.zip*'))
    for velho in antigos[:-2 * (len(partes) + 1)]:
        velho.unlink(missing_ok=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())

#!/usr/bin/env python3
# Acesso ao canal Telegram "Zim" pelo bot — somente biblioteca padrão.
# TG_BOT_TOKEN / TG_CHAT_ID vêm das variáveis de ambiente do usuário.
# Comandos:
#   --scan                     indexa documentos novos enviados/encaminhados ao bot
#   --list                     lista o índice local
#   --get <nome>               baixa/reconstrói um item do índice
#   --send <arquivo|pasta>     envia (divide em partes, grava manifesto e indexa)
import os
import sys
import json
import time
import uuid
import zipfile
import datetime
import urllib.request
import urllib.parse
from pathlib import Path

OUT = Path(r'C:\Users\maest\Backups\telegram-upload')
INDEX = OUT / 'telegram-index.json'
DOWNLOADS = OUT / 'downloads'
CHUNK = int(os.environ.get('TG_CHUNK_MB', '20')) * 1024 * 1024
TOKEN = os.environ.get('TG_BOT_TOKEN', '')
CHAT = os.environ.get('TG_CHAT_ID', '')
API = 'https://api.telegram.org/bot' + TOKEN
FILE_API = 'https://api.telegram.org/file/bot' + TOKEN


def carregar():
    OUT.mkdir(parents=True, exist_ok=True)
    if INDEX.exists():
        try:
            return json.loads(INDEX.read_text(encoding='utf-8'))
        except Exception:
            pass
    return {'last_update_id': 0, 'items': {}}


def salvar(idx):
    INDEX.write_text(json.dumps(idx, indent=2, ensure_ascii=False), encoding='utf-8')


def api(method, params=None):
    url = API + '/' + method
    if params:
        from urllib.parse import urlencode
        url += '?' + urlencode(params)
    with urllib.request.urlopen(url, timeout=60) as r:
        return json.loads(r.read().decode('utf-8'))


def api_post(method, params):
    req = urllib.request.Request(
        API + '/' + method,
        data=urllib.parse.urlencode(params).encode('utf-8'),
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode('utf-8'))


def categoria_de(texto):
    for tok in str(texto or '').split():
        if tok.startswith('#'):
            return tok[1:]
    return ''


def baixar(file_id, dest):
    info = api('getFile', {'file_id': file_id})
    fp = info['result']['file_path']
    dest.parent.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(FILE_API + '/' + fp, timeout=300) as r, open(dest, 'wb') as f:
        while True:
            b = r.read(1024 * 1024)
            if not b:
                break
            f.write(b)
    return dest.stat().st_size


def enviar(path, caption):
    boundary = '----TgFilesBoundary' + uuid.uuid4().hex
    head = (
        ('--' + boundary + '\r\nContent-Disposition: form-data; name="chat_id"\r\n\r\n' + str(CHAT) + '\r\n' +
         '--' + boundary + '\r\nContent-Disposition: form-data; name="caption"\r\n\r\n' + caption + '\r\n' +
         '--' + boundary + '\r\nContent-Disposition: form-data; name="document"; filename="' + path.name + '"\r\n' +
         'Content-Type: application/octet-stream\r\n\r\n').encode('utf-8')
    )
    tail = ('\r\n--' + boundary + '--\r\n').encode('utf-8')

    class Reader:
        def __init__(self):
            self.parts = [head]
            self.f = open(path, 'rb')
            self.done = False
        def read(self, n=-1):
            if self.parts:
                return self.parts.pop(0)
            if self.done:
                return b''
            b = self.f.read(1024 * 1024)
            if not b:
                self.done = True
                self.f.close()
                return tail
            return b
        def __len__(self):
            return len(head) + path.stat().st_size + len(tail)

    r = Reader()
    req = urllib.request.Request(
        API + '/sendDocument', data=r,
        headers={'Content-Type': 'multipart/form-data; boundary=' + boundary, 'Content-Length': str(len(r))})
    for tentativa in range(3):
        try:
            with urllib.request.urlopen(req, timeout=300) as resp:
                out = json.loads(resp.read().decode())
            if out.get('ok'):
                return out['result']['document']['file_id']
        except Exception as e:
            print('  retry %d: %s' % (tentativa + 1, str(e)[:100]))
            time.sleep(4)
    return None


def cmd_scan(idx):
    params = {'offset': idx.get('last_update_id', 0) + 1} if idx.get('last_update_id') else {}
    data = api('getUpdates', params)
    novos = 0
    for up in data.get('result', []):
        idx['last_update_id'] = max(idx.get('last_update_id', 0), up.get('update_id', 0))
        msg = up.get('message') or up.get('channel_post') or {}
        doc = msg.get('document') or {}
        if not doc.get('file_id'):
            continue
        nome = doc.get('file_name') or ('arquivo-' + str(doc.get('file_id'))[:12])
        cat = categoria_de(msg.get('caption') or '')
        idx['items'][(cat + '/' if cat else '') + nome] = {
            'kind': 'single', 'file_id': doc['file_id'],
            'size': doc.get('file_size', 0),
            'date': datetime.datetime.fromtimestamp(msg.get('date', 0)).isoformat(),
            'chat': (msg.get('chat') or {}).get('id'),
            'category': cat,
        }
        novos += 1
        print('indexado: ' + ((cat + '/') if cat else '') + nome)
    salvar(idx)
    print('novos: %d | total: %d' % (novos, len(idx['items'])))
    return 0


def cmd_list(idx, filtro=''):
    itens = idx['items']
    if filtro:
        itens = {k: v for k, v in itens.items()
                 if filtro.lower() in k.lower() or filtro.lower() in str(v.get('category', '')).lower()}
    if not itens:
        print('indice vazio' + ((' para: ' + filtro) if filtro else ''))
        return 0
    print('%-12s %-46s %9s  %s' % ('CATEGORIA', 'NOME', 'TAMANHO', 'DATA'))
    for nome, v in sorted(itens.items()):
        print('%-12s %-46s %7.1f MB  %s' % (
            (v.get('category') or '-')[:12], nome[:46], (v.get('size') or 0) / 1048576, v.get('date', '')[:19]))
    return 0


def cmd_get(idx, nome):
    item = idx['items'].get(nome)
    if not item:
        candidatos = [k for k in idx['items'] if k.lower().endswith(nome.lower())]
        if len(candidatos) == 1:
            nome = candidatos[0]
            item = idx['items'][nome]
    if not item:
        print('NAO INDEXADO: ' + nome)
        return 1
    OUT.mkdir(parents=True, exist_ok=True)
    if item['kind'] == 'single':
        dest = DOWNLOADS / nome
        n = baixar(item['file_id'], dest)
        print('BAIXADO: %s (%.1f MB)' % (dest, n / 1048576))
        return 0
    parts = item.get('parts', [])
    buf = bytearray()
    for p in parts:
        tmp = OUT / ('tmp-' + p['name'])
        baixar(p['file_id'], tmp)
        buf.extend(tmp.read_bytes())
        tmp.unlink()
        print('  parte ' + p['name'])
    final = DOWNLOADS / item.get('zip', nome)
    final.parent.mkdir(parents=True, exist_ok=True)
    final.write_bytes(buf)
    print('RECONSTRUÍDO: %s (%.1f MB)' % (final, len(buf) / 1048576))
    return 0


def cmd_send(idx, origem, cat=''):
    src = Path(origem)
    prefixo = (cat + '_') if cat else ''
    if not src.exists():
        print('NAO EXISTE: ' + src)
        return 1
    OUT.mkdir(parents=True, exist_ok=True)
    if src.is_dir():
        stamp = datetime.datetime.now().strftime('%Y%m%d-%H%M%S')
        zip_path = OUT / (src.name + '-' + stamp + '.zip')
        with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as z:
            for p in src.rglob('*'):
                if p.is_file() and 'node_modules' not in p.parts:
                    z.write(p, p.relative_to(src))
        src = zip_path
    dados = src.read_bytes()
    partes = []
    for i in range(0, len(dados), CHUNK):
        n = len(partes) + 1
        p = OUT / (prefixo + src.name + ('.%02d' % n))
        p.write_bytes(dados[i:i + CHUNK])
        partes.append(p)
    stamp = datetime.datetime.now().strftime('%Y%m%d-%H%M%S')
    enviados = []
    for i, p in enumerate(partes, 1):
        fid = enviar(p, (('#' + cat + ' ') if cat else '') + '%s - parte %d/%d' % (src.name, i, len(partes)))
        if not fid:
            print('FALHA parte %d' % i)
            return 1
        enviados.append({'name': p.name, 'file_id': fid})
        print('  parte %d/%d' % (i, len(partes)))
    manifest = {'stamp': stamp, 'zip': src.name, 'size': len(dados), 'parts': enviados}
    mp = OUT / (prefixo + src.name + '.' + stamp + '.manifest.json')
    mp.write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    enviar(mp, (('#' + cat + ' ') if cat else '') + 'MANIFESTO ' + src.name)
    chave = (cat + '/' if cat else '') + src.name
    idx['items'][chave] = {
        'kind': 'multi', 'zip': prefixo + src.name, 'size': len(dados), 'parts': enviados,
        'date': datetime.datetime.now().isoformat(), 'chat': CHAT, 'category': cat,
    }
    salvar(idx)
    print('ENVIADO E INDEXADO: %s (%.1f MB)' % (chave, len(dados) / 1048576))
    return 0


def cmd_pin(idx):
    linhas = ['ÍNDICE ZIM — arquivos no bot', '']
    for nome, v in sorted(idx['items'].items()):
        linhas.append('[%s] %s — %.1f MB' % (
            v.get('category') or 'geral', nome, (v.get('size') or 0) / 1048576))
    if len(idx['items']) == 0:
        linhas.append('(vazio)')
    linhas.append('')
    linhas.append('Use: python tools/telegram_files.py --list | --get NOME')
    texto = '\n'.join(linhas)
    out = api_post('sendMessage', {'chat_id': CHAT, 'text': texto[:3900]})
    mid = out.get('result', {}).get('message_id')
    if mid:
        link = 'https://t.me/c/' + str(CHAT).replace('-100', '') + '/' + str(mid)
        print('INDICE PUBLICADO: ' + link)
        try:
            api_post('pinChatMessage', {'chat_id': CHAT, 'message_id': mid})
            print('INDICE FIXADO no topo do canal')
        except Exception as e:
            print('nao foi possivel fixar (precisa de permissao): ' + str(e)[:100])
    return 0


def main():
    if not TOKEN or not CHAT:
        print('ERRO: defina TG_BOT_TOKEN e TG_CHAT_ID')
        return 1
    idx = carregar()
    if '--scan' in sys.argv:
        return cmd_scan(idx)
    if '--list' in sys.argv:
        i = sys.argv.index('--list')
        filtro = sys.argv[i + 1] if i + 1 < len(sys.argv) and not sys.argv[i + 1].startswith('--') else ''
        return cmd_list(idx, filtro)
    if '--get' in sys.argv:
        i = sys.argv.index('--get')
        return cmd_get(idx, sys.argv[i + 1])
    if '--send' in sys.argv:
        i = sys.argv.index('--send')
        cat = ''
        if '--cat' in sys.argv:
            c = sys.argv.index('--cat')
            cat = sys.argv[c + 1] if c + 1 < len(sys.argv) else ''
        return cmd_send(idx, sys.argv[i + 1], cat)
    if '--pin' in sys.argv:
        return cmd_pin(idx)
    if '--register' in sys.argv:
        i = sys.argv.index('--register')
        man = json.loads(Path(sys.argv[i + 1]).read_text(encoding='utf-8'))
        nome = man.get('zip') or Path(sys.argv[i + 1]).name
        idx['items'][nome] = {
            'kind': 'multi', 'zip': nome, 'size': man.get('size', 0),
            'parts': man.get('parts', []), 'date': datetime.datetime.now().isoformat(), 'chat': CHAT,
        }
        salvar(idx)
        print('REGISTRADO: %s (%d partes)' % (nome, len(man.get('parts', []))))
        return 0
    print('Uso: --scan | --list [filtro] | --get <nome> | --send <arquivo|pasta> [--cat categoria] | --pin | --register <manifest.json>')
    return 0


if __name__ == '__main__':
    sys.exit(main())

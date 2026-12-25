import os
import re
import time
import requests
from typing import Any, Dict, List
from urllib.parse import parse_qs, urlparse

BASE_URL = 'https://www.terabox.com'
APP_ID = '250528'
COOKIE_FILE = 'cookie.txt'
# The login cookie is only ever sent to these domains.
COOKIE_DOMAINS = ['.1024terabox.com', '.terabox.com', '.terabox.app', '.1024tera.com']
USER_AGENT = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/117.0.0.0 Safari/537.36'
MAX_RETRIES = 3
TIMEOUT = 30

session = requests.Session()
session.headers['User-Agent'] = USER_AGENT
tokens: Dict[str, str] = {}
dlinks: Dict[str, str] = {}
api = {'url': BASE_URL}


class CustomError(Exception):
    pass


def is_terabox_host(url: str) -> bool:
    host = '.' + (urlparse(url).hostname or '')
    return any(host.endswith('.' + domain.lstrip('.')) for domain in COOKIE_DOMAINS)


def load_cookie() -> bool:
    """Load the user's own `ndus` cookie from TERABOX_NDUS or cookie.txt."""
    value = os.environ.get('TERABOX_NDUS', '')
    if not value and os.path.exists(COOKIE_FILE):
        with open(COOKIE_FILE, 'r', encoding='utf-8') as file:
            value = file.read()
    # Accept a cookie string, a Cookie-Editor JSON export, or the bare value
    match = (re.search(r'ndus=([^;\s]+)', value)
             or re.search(r'"name"\s*:\s*"ndus"\s*,\s*"value"\s*:\s*"([^"]+)"', value))
    value = match.group(1) if match else value.strip()
    if not value:
        return False
    for domain in COOKIE_DOMAINS:
        session.cookies.set('ndus', value, domain=domain)
    return True


def request(method: str, url: str, **kwargs) -> requests.Response:
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            response = session.request(method, url, timeout=TIMEOUT, **kwargs)
            response.raise_for_status()
            return response
        except requests.exceptions.RequestException as e:
            print(f'Network error: {type(e).__name__} (attempt {attempt}/{MAX_RETRIES})')
            if attempt == MAX_RETRIES:
                raise CustomError(f'Could not reach {urlparse(url).netloc}')
            time.sleep(2)


def call_api(path: str, params: Dict[str, Any], method: str = 'GET', data: Any = None) -> Dict[Any, Any]:
    query = {'app_id': APP_ID, 'web': '1', 'channel': 'dubox', 'clienttype': '0', **tokens, **params}
    response = request(method, api['url'] + path, params=query, data=data)
    try:
        result = response.json()
    except ValueError:
        raise CustomError(f'{path}: TeraBox did not answer with JSON')
    if result.get('errno') != 0:
        raise CustomError(f"{path}: TeraBox error {result.get('errno')} {result.get('errmsg', '')}".strip())
    return result


def load_tokens(short_url: str) -> None:
    """Read the page tokens that TeraBox expects on its API calls."""
    response = request('GET', f'{BASE_URL}/sharing/link', params={'surl': short_url[1:]})
    # TeraBox may redirect to a regional domain: the tokens are only valid there.
    final = urlparse(response.url)
    api['url'] = f'{final.scheme}://{final.netloc}' if is_terabox_host(response.url) else BASE_URL
    html = response.text
    js_token = re.search(r'fn%28%22([^%]+)%22%29', html)
    log_id = re.search(r'dp-logid=(\w+)', html)
    if js_token:
        tokens['jsToken'] = js_token.group(1)
    if log_id:
        tokens['dp-logid'] = log_id.group(1)


def build_items(files: List[Dict[Any, Any]], short_url: str) -> List[Dict[Any, Any]]:
    items = []
    for file in files:
        is_dir = str(file['isdir']) == '1'
        if file.get('dlink'):
            dlinks[str(file['fs_id'])] = file['dlink']
        items.append({
            'fs_id': file['fs_id'],
            'is_dir': 1 if is_dir else 0,
            'size': file.get('size'),
            'filename': file['server_filename'],
            'children': list_folder(short_url, file['path']) if is_dir else None,
        })
    return items


def list_folder(short_url: str, path: str) -> List[Dict[Any, Any]]:
    files, page, size = [], 1, 100
    while True:
        data = call_api('/share/list', {'shorturl': short_url[1:], 'root': '0', 'dir': path, 'page': page, 'num': size})
        files += data['list']
        if len(data['list']) < size:
            return build_items(files, short_url)
        page += 1


def get_info(short_url: str, pwd: str) -> Dict[Any, Any]:
    load_tokens(short_url)
    if pwd:
        call_api('/share/verify', {'surl': short_url[1:]}, method='POST', data={'pwd': pwd})
    data = call_api('/api/shorturlinfo', {'shorturl': short_url, 'root': '1'})
    return {
        'shareid': data['shareid'],
        'uk': data['uk'],
        'sign': data['sign'],
        'timestamp': data['timestamp'],
        'list': build_items(data['list'], short_url),
    }


def get_download(short_url: str, pwd: str, shareid: str, uk: str, sign: str, timestamp: str, fs_id: str) -> str:
    # Logged-in users get the link in the file list, anonymous users get an empty one.
    dlink = dlinks.get(str(fs_id))
    if not dlink and not session.cookies.get('ndus', domain=COOKIE_DOMAINS[0]):
        raise CustomError('TeraBox only gives download links to logged-in users, see "Login" in README.md')
    if not dlink:
        dlink = call_api('/share/download', {
            'shareid': shareid,
            'uk': uk,
            'sign': sign,
            'timestamp': timestamp,
            'primaryid': shareid,
            'product': 'share',
            'nozip': '0',
            'fid_list': f'[{fs_id}]',
        }).get('dlink')
    if not dlink:
        raise CustomError('TeraBox returned no download link (is the cookie still valid?)')
    response = request('GET', dlink, stream=True)
    response.close()
    if 'json' in response.headers.get('Content-Type', '') and 'attachment' not in response.headers.get('Content-Disposition', ''):
        raise CustomError('TeraBox refused the download (is the cookie still valid?)')
    return response.url


def get_download_headers(url: str) -> Dict[str, str]:
    """Headers aria2 must send: same User-Agent as the API calls, cookie for TeraBox only."""
    headers = {'User-Agent': USER_AGENT}
    ndus = session.cookies.get('ndus', domain=COOKIE_DOMAINS[0])
    if ndus and is_terabox_host(url):
        headers['Cookie'] = f'ndus={ndus}'
    return headers


def getInfoItems(info: Dict[Any, Any]) -> Dict[str, List]:
    data = []
    def getItemRecursive(item: Dict[Any, Any], file_path = '', folder_path = ''):
        if(item['is_dir'] == '1' or item['is_dir'] == 1):
            folder_path = folder_path + '/' + item['filename']
            for item in item['children']:
                getItemRecursive(item, file_path, folder_path)
        else:
            file_path = folder_path + '/' + item['filename']
            # print(file_path)
            data.append({'fs_id': item['fs_id'], 'file_name': item['filename'], 'dir_name': folder_path, 'file_path': file_path})
    
    for item in info['list']:
        getItemRecursive(item)
    
    return {'items': data}


def find_short_url(url: str) -> str:
    parts = urlparse(url)
    surl = parse_qs(parts.query).get('surl')
    if surl:
        return '1' + surl[0]
    match = re.search(r'/s/(1[\w-]+)', parts.path)
    return match.group(1) if match else ''


def get_short_url(url: str) -> str:
    url = url.strip()
    short_url = find_short_url(url)
    if not short_url and url.startswith('http'):
        # Link shorteners (tinyurl...): follow them, without any cookie.
        try:
            short_url = find_short_url(requests.get(url, timeout=TIMEOUT, stream=True).url)
        except requests.exceptions.RequestException:
            pass
    if not short_url:
        raise CustomError('This is not a TeraBox share link (expected https://.../s/1...)')
    return short_url

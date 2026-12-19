"""No browser, redirects, cookies, proxy inheritance, login or arbitrary URL input."""
import json
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def read(url, *, allowed, body=None, headers=None, limit=900_000, timeout=7):
    if url not in allowed:
        raise ValueError('endpoint denied')
    opener = build_opener(ProxyHandler({}), NoRedirect())
    h = {'User-Agent':'SarabWaSanad/1.0 read-only', 'Accept-Encoding':'identity'}
    h.update(headers or {})
    data = None if body is None else json.dumps(body,ensure_ascii=False).encode()
    if data is not None:
        h['Content-Type']='application/json'
    with opener.open(Request(url,data=data,headers=h),timeout=timeout) as response:
        if response.headers.get('Content-Encoding','identity') not in ('identity',''):
            raise ValueError('unexpected encoding')
        raw = response.read(limit + 1)
    if len(raw) > limit:
        raise ValueError('response too large')
    return raw

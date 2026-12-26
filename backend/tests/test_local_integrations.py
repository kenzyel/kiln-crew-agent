import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread


def test_local_registry_and_initialize(client, auth_headers, tmp_path):
    class LocalServer(BaseHTTPRequestHandler):
        def do_POST(self):
            payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            assert payload["method"] == "initialize"
            assert not self.headers.get("x-kiln-token")
            self.send_response(200)
            self.send_header("content-type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"jsonrpc":"2.0","id":payload["id"],"result":{
                "protocolVersion":"2025-03-26","serverInfo":{"name":"test-local","version":"1"}
            }}).encode())

    url = "/api/v1/mcp"
    with ThreadingHTTPServer(("127.0.0.1",0), LocalServer) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        data = {"name":"Local","endpoint":f"http://localhost:{server.server_port}/mcp","root":str(tmp_path)}
        try:
            result = client.post(url+"/test", headers=auth_headers,json=data)
            assert result.json()["name"] == "test-local"
        finally:
            server.shutdown()
    assert client.post(url+"/test",headers=auth_headers,json={**data,"endpoint":"https://example.com"}).status_code==422
    saved=client.post(url,headers=auth_headers,json=data).json()
    assert saved["id"] and saved["read"] and not saved["write"]
    assert client.get(url,headers=auth_headers).json()==[saved]
    saved.update(enabled=False)
    assert not client.post(url,headers=auth_headers,json=saved).json()["enabled"]
    assert client.delete(url+"/"+saved["id"],headers=auth_headers).status_code==204
    assert not client.get(url,headers=auth_headers).json()


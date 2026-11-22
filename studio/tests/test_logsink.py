import socket
import time
from wheelxr.logsink import LogSink


def test_receives_lines(tmp_path):
    out = tmp_path / "logs" / "q.log"
    sink = LogSink(out, host="127.0.0.1", port=0).start()
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.sendto(b"hello world", ("127.0.0.1", sink.port))
    s.sendto("line1\nline2\n".encode(), ("127.0.0.1", sink.port))
    s.close()
    for _ in range(50):
        if sink.count >= 3:
            break
        time.sleep(0.05)
    sink.stop()
    text = out.read_text(encoding="utf-8")
    assert "hello world" in text and "line1" in text and "line2" in text
    assert sink.count == 3

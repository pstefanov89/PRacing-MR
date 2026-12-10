"""game_state: в колата ли е играчът по телеметрията на играта (разборът над байтове, без истинска игра)."""
import struct

from pracing_mr import game_state as gs
from pracing_mr import shm
from pracing_mr.engine import Engine
from pracing_mr.settings import StudioSettings


def reader(buf: bytes):
    def read(off, n):
        if off < 0 or off + n > len(buf):
            raise ValueError("out")
        return buf[off:off + n]
    return read


def irsdk(on_track: bool, connected=True, vtype=gs.IRSDK_BOOL, newest=1) -> bytes:
    """Минимален irsdk: 2 променливи, 2 буфера; новият (по tickCount) носи стойността."""
    var_off, buf_offs = 200, (600, 700)
    hdr = gs.IRSDK_HEADER.pack(2, 1 if connected else 0, 60, 0, 0, 0, 2, var_off, 2, 64, 0, 0)
    bufs = b"".join(gs.IRSDK_VARBUF.pack(10 if i == newest else 5, buf_offs[i], 0, 0) for i in range(2))
    vars_ = (gs.IRSDK_VAR.pack(4, 0, 1, False, b"Speed", b"", b"m/s") +
             gs.IRSDK_VAR.pack(vtype, 8, 1, False, b"IsOnTrack", b"", b""))
    data = bytearray(800)
    data[:len(hdr)] = hdr
    data[gs.IRSDK_VARBUF_AT:gs.IRSDK_VARBUF_AT + len(bufs)] = bufs
    data[var_off:var_off + len(vars_)] = vars_
    data[buf_offs[newest] + 8] = 1 if on_track else 0
    data[buf_offs[1 - newest] + 8] = 0 if on_track else 1  # старият буфер казва обратното
    return bytes(data)


def test_irsdk_on_track_from_the_newest_buffer():
    assert gs.IRSDK_VAR.size == 144 and gs.IRSDK_HEADER.size == 48
    assert gs.parse_irsdk(reader(irsdk(True))) is True
    assert gs.parse_irsdk(reader(irsdk(False))) is False
    assert gs.parse_irsdk(reader(irsdk(True, newest=0))) is True


def test_irsdk_not_connected_or_odd_is_unknown():
    assert gs.parse_irsdk(reader(irsdk(True, connected=False))) is None
    assert gs.parse_irsdk(reader(irsdk(True, vtype=4))) is None


def test_pcars2_game_states():
    st = lambda v: gs.parse_pcars2(reader(struct.pack("<3I", 1, 2, v)))
    assert st(0) is None and st(1) is False and st(2) is True and st(3) is True and st(6) is False


def test_ac_live_until_packets_stop():
    ac = gs.AcState()
    page = lambda packet, status: reader(struct.pack("<2i", packet, status))
    assert ac.parse(page(1, 0), 0.0) is False          # зареждане/меню
    assert ac.parse(page(2, gs.AC_LIVE), 1.0) is True
    assert ac.parse(page(2, gs.AC_LIVE), 5.0) is None  # спрял packetId: паметта е останала след играта
    assert ac.parse(page(2, gs.AC_PAUSE), 9.0) is True  # пауза: packetId не се мени, но си в колата


class FakeView:
    def __init__(self, data):
        self.data = data

    def ok(self):
        return self.data is not None

    def read(self, off, n):
        return reader(self.data)(off, n)

    def close(self):
        pass


def test_game_from_the_layer_log_app_name():
    assert gs.game_of_app("iRacingSim64DX11") == gs.IRSDK_NAME
    assert gs.game_of_app("Assetto Corsa") == gs.AC_NAME
    assert gs.game_of_app("AMS2AVX") == gs.PCARS2_NAME
    assert gs.game_of_app("pracing_mr_probe") is None


def test_running_game_decides_and_loading_counts_as_not_in_car():
    # 10.12: паметта на iRacing остава след играта и по време на зареждане е „несвързана“
    pages = {gs.AC_NAME: struct.pack("<2i", 1, gs.AC_LIVE), gs.IRSDK_NAME: irsdk(True, connected=False)}
    app = ["iRacingSim64DX11"]
    opened = []

    class LiveView(FakeView):  # чете текущото съдържание (паметта на играта се мени, отворена веднъж)
        def __init__(self, name):
            self.name = name
            super().__init__(pages.get(name))

        def read(self, off, n):
            return reader(pages[self.name])(off, n)

    def opener(name):
        opened.append(name)
        return LiveView(name)
    g = gs.GameState(opener=opener, app=lambda: app[0])
    assert g.in_car(0.0) is False                    # iRacing зарежда: не в колата (AC паметта не се гледа)
    pages[gs.IRSDK_NAME] = irsdk(True)
    assert g.in_car(0.5) is True                     # отворената памет се чете пак
    app[0] = None
    assert g.in_car(1.0) is True                     # името се гледа през APP_S
    assert g.in_car(3.0) is None                     # няма пусната игра: слоят решава сам
    app[0] = "AMS2AVX"
    assert g.in_car(6.0) is False                    # AMS2 без памет (не е включена/зарежда)
    assert gs.AC_NAME not in opened


def test_engine_sends_in_car_flags():
    class Game:
        state = None

        def in_car(self, now):
            return self.state
    game, block = Game(), shm.SharedBlock()
    eng = Engine(StudioSettings(), block=block, clock=lambda: 0.0, game=game)
    eng.step(0.0)
    assert block.read()["flags"] == 0
    game.state = False
    eng.step(1.0)
    assert block.read()["flags"] == shm.FLAG_GAME_KNOWN
    game.state = True
    eng.step(1.1)  # под GAME_POLL_S: още старото
    assert block.read()["flags"] == shm.FLAG_GAME_KNOWN
    eng.step(1.3)
    assert block.read()["flags"] == shm.FLAG_GAME_KNOWN | shm.FLAG_IN_CAR

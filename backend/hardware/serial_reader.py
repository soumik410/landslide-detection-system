import json, random, time, logging
from datetime import datetime, timezone
# TERRAWATCH_RAW_RECORD_V1
from pathlib import Path
from config.settings import settings, BASE_DIR

logger = logging.getLogger(__name__)
# Known Arduino and common USB-UART bridges. AUTO never picks among multiple candidates.
USB_VIDS = {0x2341, 0x2A03, 0x1A86, 0x10C4, 0x0403, 0x239A, 0x303A}

class SerialReader:
    def __init__(self):
        self.mode=settings.source; self._ser=None; self._file=None; self.eof=False; self.index=0
        self.rng=random.Random(42)
        self.generation=0; self.port=None; self.connection_state='waiting_for_hardware'; self.detail=''
        self._retry_at=0.; self._last_line=None
        if self.mode=='replay':
            path=Path(settings.REPLAY_FILE); path=path if path.is_absolute() else BASE_DIR/path
            self._file=path.open(encoding='utf-8-sig')
        # Hardware is opened lazily: no Arduino is required to start FastAPI.

    def _connect(self):
        if time.monotonic()<self._retry_at: return False
        self._retry_at=time.monotonic()+2
        import serial
        try:
            port=settings.SERIAL_PORT.strip()
            if port.upper()=='AUTO':
                from serial.tools import list_ports
                candidates=[p.device for p in list_ports.comports() if p.vid in USB_VIDS or 'arduino' in (p.description or '').lower()]
                if len(candidates)!=1:
                    self.detail='No supported USB serial device found' if not candidates else 'Multiple USB serial devices; set SERIAL_PORT to the Arduino COM port'
                    return False
                port=candidates[0]
            self._ser=serial.Serial(port,settings.SERIAL_BAUDRATE,timeout=settings.SERIAL_TIMEOUT)
            self.port=port; self.generation+=1; self.index=0; self._last_line=time.monotonic()
            self.connection_state='waiting_for_frames'; self.detail='Serial port open; waiting for JSON'
            logger.info('Connected to live Arduino serial port %s',port)
            return True
        except (serial.SerialException,OSError) as exc:
            self.connection_state='waiting_for_hardware'; self.detail=str(exc); self.port=None
            return False

    def _disconnect(self,detail):
        if self._ser is not None:
            try: self._ser.close()
            except Exception: pass
        self._ser=None; self.port=None; self.connection_state='waiting_for_hardware'; self.detail=detail
        self._retry_at=time.monotonic()+2

    def read_raw(self):
        self.last_packet = None
        if self.mode=='simulation':
            r=self.rng; self.index+=1
            return {'moisture':r.randint(3,10),'rain':r.randint(8,16),'dist_cm':60+r.gauss(0,.2),'ax':-9.6+r.gauss(0,.03),'ay':.55+r.gauss(0,.03),'az':-1+r.gauss(0,.03),'gx':-1.7+r.gauss(0,.05),'gy':1.55+r.gauss(0,.05),'gz':1.4+r.gauss(0,.05)}
        if self.mode=='hardware':
            import serial
            if self._ser is None and not self._connect(): return None
            try:
                packet=self._ser.readline()
                if packet: self.last_packet=(datetime.now(timezone.utc).isoformat(), packet)
                line=packet.decode('utf-8',errors='replace')
            except (serial.SerialException,OSError) as exc:
                self._disconnect(str(exc)); return None
            if not line:
                if time.monotonic()-self._last_line>=5:
                    self.connection_state='waiting_for_frames'; self.detail='No serial frames for 5 seconds'
                return None
            self._last_line=time.monotonic(); self.connection_state='receiving'; self.detail=''
        else:
            line=self._file.readline()
            if not line: self.eof=True; return None
        self.index+=1
        try: return json.loads(line)
        except ValueError: return None

    def close(self):
        if self._ser: self._ser.close()
        if self._file: self._file.close()

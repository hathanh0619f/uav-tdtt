"""Rasterise Qt HUD in an isolated interpreter. Only the GUI owns OpenGL."""
import atexit
import multiprocessing as mp
from multiprocessing.shared_memory import SharedMemory
import os
from time import perf_counter
from types import SimpleNamespace

def _child(conn):
    conn.send(("startup", perf_counter()))
    from PyQt6.QtGui import QGuiApplication,QFont,QMatrix4x4,QImage
    from PyQt6 import sip
    if os.name == "nt":
        # A late HUD frame otherwise triggers duplicate local rendering under load.
        # Scope the request to this child thread; leave other processes untouched.
        from PyQt6.QtCore import QThread
        thread = QThread.currentThread()
        thread.setPriority(QThread.Priority.HighPriority)
        if hasattr(QThread, "QualityOfService") and hasattr(thread, "setServiceLevel"):
            thread.setServiceLevel(QThread.QualityOfService.High)
    conn.send(("startup", perf_counter()))
    from gl_renderer_3d import _RasterHud
    import ctypes
    conn.send(("startup", perf_counter()))
    app=QGuiApplication([])
    # Populate the font engine before advertising readiness. The first text
    # draw can trigger Windows font discovery, especially after cold start.
    from PyQt6.QtGui import QPainter
    tile=QImage(160,32,QImage.Format.Format_ARGB32_Premultiplied)
    tile.fill(0)
    painter=QPainter(tile)
    try:
        for family,weight in (("Consolas",QFont.Weight.Bold),("Segoe UI",QFont.Weight.DemiBold)):
            painter.setFont(QFont(family,9,weight))
            painter.drawText(0,18,"Độ cao 0123456789 m")
    finally:
        painter.end()
    raster=memory=previous=None
    conn.send("ready")
    try:
        while True:
            task=conn.recv()
            if task is None:
                return
            name,snapshot,key,fonts,reset=task
            if memory is None or memory.name!=name:
                raster=previous=None
                if memory: memory.close()
                memory=SharedMemory(name=name)
                def restore(table):
                    result={}
                    for k,v in table.items():
                        f=QFont()
                        f.fromString(v)
                        result[k]=f
                    return result
                raster=_RasterHud(SimpleNamespace(_fonts_wide=restore(fonts[0]),_fonts_narrow=restore(fonts[1])))
                previous=None
            if getattr(raster,"_layer_size",None)!=key[:3]:
                w,h,dpr=key[:3]
                w,h=round(w*dpr),round(h*dpr)
                address=ctypes.addressof(ctypes.c_char.from_buffer(memory.buf))
                raster._buffers=[]
                for slot in range(2):
                    ptr=sip.voidptr(address+slot*w*h*4)
                    surface=QImage(ptr,w,h,w*4,QImage.Format.Format_ARGB32_Premultiplied)
                    surface.setDevicePixelRatio(dpr)
                    raster._buffers.append(surface)
                raster._layer_size=key[:3]
                raster._diff=None
                previous=None
            for k in ("last_view","last_proj"):
                setattr(snapshot.gl,k,QMatrix4x4(*getattr(snapshot.gl,k)))
            image,hits,_,_,_,regions=raster.render(snapshot,key,None if reset else previous)
            previous=image
            offset=int(image.constBits())-address
            if offset not in (0,w*h*4): raise RuntimeError("Detached raster")
            conn.send(({k:v.getRect() for k,v in hits.items()},regions,offset))
    except (EOFError,BrokenPipeError,ConnectionResetError):
        pass
    finally:
        if memory: memory.close()

class Worker:
    process=memory=last=pipe=_font_mapping=None
    failed=False
    ready=False
    retry_at=0.
    warming=None
    def close(self):
        if self.pipe:
            try: self.pipe.send(None)
            except OSError: pass
            self.pipe.close()
            self.pipe=None
        if self.process and self.process.pid:
            self.process.join(.2)
            if self.process.is_alive():
                self.process.terminate()
                self.process.join(.2)
        if self.memory:
            self.memory.close()
            self.memory.unlink()
            self.memory=None
        self.mapping=self._font_mapping=None
        self.process=self.last=self.warming=None
        self.ready=False

    def _start(self):
        if self.process:
            return
        ctx=mp.get_context("spawn")
        self.pipe,child=ctx.Pipe()
        try:
            self.process=ctx.Process(target=_child,args=(child,),daemon=True)
            self.process.start()
            self.started=perf_counter()
        finally:
            child.close()

    def prepare(self):
        # Called on the same single-thread executor as render, not on Qt.
        if self.failed or os.environ.get("CODE_UAV_HUD_THREAD")=="1":
            return
        try:
            self._start()
        except Exception:
            import traceback
            traceback.print_exc()
            self.close()

    def _check_ready(self):
        # A queued acknowledgement wins even after a pause or a slow launch.
        # Apply the watchdog to stalled stages. A queued progress message
        # must not extend the deadline beyond its actual send time.
        while self.pipe.poll():
            message=self.pipe.recv()
            if message == "ready":
                self.ready=True
                self.warming=0.
                return True
            if not (isinstance(message,tuple) and len(message)==2 and message[0]=="startup"):
                raise RuntimeError("Unexpected HUD startup response")
            self.started=max(self.started,message[1])
        if not self.process.is_alive() or perf_counter()-self.started>30:
            raise TimeoutError("HUD startup")
        return self.ready

    def render(self,raster,snapshot,key,previous):
        if self.failed and perf_counter()>=self.retry_at:
            self.failed=False
        if self.failed or os.environ.get("CODE_UAV_HUD_THREAD")=="1":
            return raster.render(snapshot,key,previous)
        from PyQt6.QtCore import QRectF
        from PyQt6.QtGui import QImage
        from copy import copy
        start=perf_counter()
        try:
            self._start()
            if not self.ready and not self._check_ready():
                return raster.render(snapshot,key,previous)
            if self.warming:
                if not self.pipe.poll():
                    if perf_counter()-self.warming>4:
                        raise TimeoutError("HUD worker unresponsive for 4 s")
                    return raster.render(snapshot,key,previous)
                self.pipe.recv()
                self.warming=None
            w,h,dpr=key[:3]
            w,h=round(w*dpr),round(h*dpr)
            if not self.memory or self.memory.size<w*h*8:
                if self.memory:
                    self.memory.close()
                    self.memory.unlink()
                self.memory=SharedMemory(create=True,size=w*h*8)
                if os.name=="nt":
                    import mmap
                    # Own a separate read-only mapping. Each frame keeps its
                    # mapping alive through GL upload, even during a resize.
                    self.mapping=mmap.mmap(-1,w*h*8,tagname=self.memory.name,access=mmap.ACCESS_READ)
                self.last=None
            remote=copy(snapshot)
            remote.gl=copy(snapshot.gl)
            for k in ("last_view","last_proj"):
                setattr(remote.gl,k,getattr(snapshot.gl,k).copyDataTo())
            # The child restores fonts only when it attaches to a new mapping.
            fonts = None
            if self._font_mapping is not self.memory:
                fonts = [{k:f.toString() for k,f in table.items()}
                         for table in (raster._fonts_wide,raster._fonts_narrow)]
            self.pipe.send((self.memory.name,remote,key,fonts,previous is None or previous is not self.last))
            self._font_mapping = self.memory
            if self.warming==0.:
                # Keep producing frames locally during font loading in the child.
                self.warming=perf_counter()
                return raster.render(snapshot,key,previous)
            if not self.pipe.poll(.15):
                # Keep the pipe open. The child still owns the pending slot.
                # As on first use, drain one late response before submitting
                # another job, and force a full refresh across the handoff.
                self.warming=perf_counter()
                self.last=None
                return raster.render(snapshot,key,previous)
            hits,regions,offset=self.pipe.recv()
            if os.name=="nt":
                view=memoryview(self.mapping)[offset:offset+w*h*4]
                frame=QImage(view,w,h,w*4,QImage.Format.Format_ARGB32_Premultiplied)
                frame.storage=view
            else:
                frame=QImage(self.memory.buf[offset:offset+w*h*4],w,h,w*4,QImage.Format.Format_ARGB32_Premultiplied).copy()
            frame.setDevicePixelRatio(dpr)
            self.last=frame
            return frame,{k:QRectF(*v) for k,v in hits.items()},key,perf_counter()-start,previous,regions
        except Exception:
            import traceback
            traceback.print_exc()
            self.failed=True
            self.retry_at=perf_counter()+2.
            self.close()
            return raster.render(snapshot,key,previous)

worker=Worker()
atexit.register(worker.close)

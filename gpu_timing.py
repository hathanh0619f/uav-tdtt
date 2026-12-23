"""Nonblocking GL_TIME_ELAPSED queries, owned by one OpenGL context."""
import ctypes as c
from collections import deque

U=c.c_uint
def proc(ctx,name,*args):
    addr=ctx.getProcAddress(name.encode())
    if not addr or int(addr)<4:
        raise RuntimeError(name)
    return getattr(c,"WINFUNCTYPE",c.CFUNCTYPE)(None,*args)(int(addr))

class Timer:
    def __init__(self,ctx):
        self.begin=proc(ctx,"glBeginQuery",U,U)
        self.end=proc(ctx,"glEndQuery",U)
        self.available=proc(ctx,"glGetQueryObjectuiv",U,U,c.POINTER(U))
        self.read=proc(ctx,"glGetQueryObjectui64v",U,U,c.POINTER(c.c_uint64))
        ids=(U*12)()
        proc(ctx,"glGenQueries",c.c_int,c.POINTER(U))(12,ids)
        self.free=list(ids)
        self.pending=deque()
        self.samples={}
        self.serial=0

    def start(self):
        self.serial+=1
        while self.pending:
            seq,q=self.pending[0]
            ready=U()
            self.available(q,0x8867,c.byref(ready))
            if not ready.value:
                break
            ns=c.c_uint64()
            self.read(q,0x8866,c.byref(ns))
            self.samples[seq]=ns.value/1e6
            self.pending.popleft()
            self.free.append(q)
        self.active=self.free.pop() if self.free else None
        if self.active:
            self.begin(0x88BF,self.active)

    def stop(self):
        if self.active:
            self.end(0x88BF)
            self.pending.append((self.serial,self.active))

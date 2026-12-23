"""Premultiplied Qt HUD composited into the existing 3D framebuffer."""
import ctypes as c
from PyQt6.QtGui import QMatrix4x4
from PyQt6.QtOpenGL import QOpenGLTextureBlitter

TEXTURE_2D, RGBA8, BGRA, BYTE = 0x0DE1, 0x8058, 0x80E1, 0x1401
BLEND, DEPTH_TEST = 0x0BE2, 0x0B71

def changed_regions(image,previous,side=128,scratch=None):
    """Compare complete BGRA pixels, including regions cleared by a moving symbol."""
    if previous is None or image.size()!=previous.size():
        return None
    import numpy as np
    w,h=image.width(),image.height()
    def pixels(frame):
        ptr=frame.constBits()
        ptr.setsize(frame.sizeInBytes())
        return np.frombuffer(ptr,np.uint32).reshape(h,w)
    changed=np.not_equal(pixels(image),pixels(previous),out=scratch)
    # First collapse groups of adjacent scan lines with NumPy's contiguous
    # SIMD reduction. Only a few rows remain for the horizontal boundaries.
    full_rows=h//side*side
    stripes=changed[:full_rows].reshape(-1,side,w).any(axis=1)
    if full_rows<h:
        stripes=np.vstack((stripes,changed[full_rows:].any(axis=0)))
    tiles=np.logical_or.reduceat(stripes,np.arange(0,w,side),axis=1)
    if tiles.mean()>.58:
        return None
    regions=[]
    last={}
    for row,mask in enumerate(tiles.tolist()):
        runs={}
        x=0
        while x<len(mask):
            if not mask[x]:
                x+=1
                continue
            left=x
            while x<len(mask) and mask[x]:
                x+=1
            bottom=min(h,(row+1)*side)
            if (left,x) in last:
                rect=last[left,x]
                rect[3]=bottom-rect[1]
            else:
                rect=[left*side,row*side,min(w,x*side)-left*side,bottom-row*side]
                regions.append(rect)
            runs[left,x]=rect
        last=runs
    if len(regions)>18:
        return None
    # Tighten the dirty rectangles on the raster worker. Pixels cleared
    # since the last frame are included in the same comparison.
    for rect in regions:
        x,y,rw,rh=rect
        area=changed[y:y+rh,x:x+rw]
        rows=np.flatnonzero(area.any(axis=1))
        cols=np.flatnonzero(area.any(axis=0))
        rect[:]=[x+int(cols[0]),y+int(rows[0]),int(cols[-1]-cols[0]+1),int(rows[-1]-rows[0]+1)]
    return regions


class HudTexture:
    def __init__(self,gl):
        self.gl=gl
        self.blitter=QOpenGLTextureBlitter()
        self.identity=QMatrix4x4()
        self.texture=c.c_uint()
        self.size=None
        self.valid=self.blitter.create()
        if not self.valid:
            return
        gl.glGenTextures(1,c.byref(self.texture))
        gl.glBindTexture(TEXTURE_2D,self.texture)
        for param in (0x2801,0x2800):  # minification, magnification
            gl.glTexParameteri(TEXTURE_2D,param,0x2600)
        gl.glBindTexture(TEXTURE_2D,0)

    def upload(self,image,regions=None):
        if regions==[] and self.size==(image.width(),image.height()):
            return
        gl=self.gl
        size=image.width(),image.height()
        bits=c.c_void_p(int(image.constBits()))
        gl.glBindTexture(TEXTURE_2D,self.texture)
        if size!=self.size:
            gl.glTexImage2D(TEXTURE_2D,0,RGBA8,*size,0,BGRA,BYTE,bits)
            self.size=size
        elif regions is not None:
            gl.glPixelStorei(0x0CF2,size[0])  # GL_UNPACK_ROW_LENGTH, in pixels
            try:
                for x,y,w,h in regions:
                    offset=bits.value+4*(y*size[0]+x)
                    gl.glTexSubImage2D(TEXTURE_2D,0,x,y,w,h,BGRA,BYTE,c.c_void_p(offset))
            finally:
                gl.glPixelStorei(0x0CF2,0)
        else:
            gl.glTexSubImage2D(TEXTURE_2D,0,0,0,*size,BGRA,BYTE,bits)
        gl.glBindTexture(TEXTURE_2D,0)

    def draw(self):
        gl=self.gl
        gl.glDisable(DEPTH_TEST)
        gl.glEnable(BLEND)
        gl.glBlendFunc(1,0x0303)  # ONE, ONE_MINUS_SRC_ALPHA
        self.blitter.bind()
        self.blitter.blit(self.texture.value,self.identity,QOpenGLTextureBlitter.Origin.OriginTopLeft)
        self.blitter.release()
        gl.glDisable(BLEND)
        gl.glEnable(DEPTH_TEST)

    def close(self):
        if self.texture.value:
            self.gl.glDeleteTextures(1,c.byref(self.texture))
        self.blitter.destroy()

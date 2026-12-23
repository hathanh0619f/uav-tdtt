"""Independent loopback example for CODE UAV TO PASS. Default mode only reads."""
import argparse
import json
import socket
import struct
import time

HOST="127.0.0.1"
EXTRA={0:50,1:124,30:39,33:104,76:152}

def checksum(body):
    crc=65535
    for b in body+bytes([EXTRA[body[4]]]):
        crc ^= b
        for _ in range(8):
            crc=(crc>>1) ^ (0x8408 if crc&1 else 0)
    return struct.pack("<H",crc)

def command(cmd,alt=0):
    payload=struct.pack("<7fHBBB",0,0,0,0,0,0,alt,cmd,1,1,0)
    body=bytes([33,0,255,190,76])+payload
    return bytes([254])+body+checksum(body)

def decode(packet):
    if packet[0]!=254 or len(packet)!=packet[1]+8 or checksum(packet[1:-2])!=packet[-2:]:
        raise ValueError("Invalid MAVLink 1 frame")
    kind=packet[5]
    fmt={0:"<IBBBBB",1:"<IIIHHh6Hb",30:"<I6f",33:"<IiiiihhhH"}[kind]
    return kind,struct.unpack(fmt,packet[6:-2])

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--ports",nargs=3,type=int,default=(14550,14551,14552))
    parser.add_argument("--demo",action="store_true",help="Simulator only: take off and land")
    args=parser.parse_args()
    binary,rx,telemetry=args.ports
    with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as mav, socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as js:
        for sock,port in ((mav,binary),(js,telemetry)):
            sock.bind((HOST,port))
            sock.settimeout(4)
        seen={}
        for _ in range(8):
            k,fields=decode(mav.recv(2048))
            seen[k]=fields
            if len(seen)==4: break
        if len(seen)!=4: raise RuntimeError("Missing MAVLink frames")
        print("CRC OK",sorted(seen),"battery %",seen[1][-1],"N/E/down cm/s",seen[33][5:8])
        def read():
            data=json.loads(js.recv(8192))
            print(data["mode"],round(data["time_s"],2),data["z_m"],round(data["error_m"],2))
            return data
        state=read()
        if not args.demo: return
        if state["armed"] or state["mode"]!="DISARMED":
            raise RuntimeError("Start with a reset simulator")
        dest=(HOST,rx)
        mav.sendto(command(22,8),dest)
        start=time.monotonic()
        try:
            while time.monotonic()-start<12:
                state=read()
                if state["armed"] and state["z_m"]>3: break
            else: raise TimeoutError("Takeoff")
        finally:
            js.sendto(json.dumps({"cmd":"LAND"}).encode(),dest)
        while time.monotonic()-start<35:
            state=read()
            if not state["armed"] and state["mode"]=="DISARMED" and state["z_m"]<.2:
                print("LAND OK")
                return
        raise TimeoutError("Landing")

if __name__=="__main__":
    main()

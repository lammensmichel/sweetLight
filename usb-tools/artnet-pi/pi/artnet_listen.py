#!/usr/bin/env python3
# Ecoute brute UDP 6454 : affiche tout paquet Art-Net recu. Compatible Python 3.5.
import socket, time, sys

DUR = int(sys.argv[1]) if len(sys.argv) > 1 else 40
OPS = {0x2000: "ArtPoll", 0x2100: "ArtPollReply", 0x5000: "ArtDmx",
       0x5200: "ArtNzs", 0x2300: "ArtDiagData", 0xf800: "ArtTrigger"}

s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
try:
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
except OSError:
    pass
s.bind(("", 6454))
s.settimeout(1)
print("ecoute 6454 pendant %ds..." % DUR)
sys.stdout.flush()

t0 = time.time()
seen = {}
while time.time() - t0 < DUR:
    try:
        pkt, frm = s.recvfrom(2048)
    except socket.timeout:
        continue
    if pkt[:7] != b"Art-Net":
        print("  %s:%d  NON-ArtNet  %do  %s" % (frm[0], frm[1], len(pkt), pkt[:16].hex()))
        sys.stdout.flush()
        continue
    op = pkt[8] | (pkt[9] << 8)
    name = OPS.get(op, "op=0x%04x" % op)
    extra = ""
    ukey = ""
    if op == 0x5000 and len(pkt) >= 18:
        ua = ((pkt[15] & 0x7f) << 8) | pkt[14]
        ln = (pkt[16] << 8) | pkt[17]
        nz = sum(1 for b in pkt[18:18 + ln] if b)
        ukey = str(ua)
        extra = "  univers=%d (net%d/sub%d/u%d)  %d canaux, %d !=0" % (
            ua, pkt[15] & 0x7f, (pkt[14] >> 4) & 0xf, pkt[14] & 0xf, ln, nz)
    key = (frm[0], op, ukey)
    seen[key] = seen.get(key, 0) + 1
    if seen[key] <= 3 or seen[key] % 40 == 0:
        print("  %s:%-5d  %s%s   (#%d)" % (frm[0], frm[1], name, extra, seen[key]))
        sys.stdout.flush()

print("--- resume ---")
for k in sorted(seen):
    ip, op, u = k
    print("  %s  %s  univ=%s  x%d" % (ip, OPS.get(op, hex(op)), u or "-", seen[k]))
if not seen:
    print("  RIEN RECU.")

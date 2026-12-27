"""Make an original three-size DIB application icon, no external artwork."""
from pathlib import Path
from struct import pack
def bitmap(n):
    b=bytearray()
    for j in reversed(range(n)):
        for i in range(n):
            r=g=bl=a=0
            for iy in range(4):
                for ix in range(4):
                    x=(i+(ix+.5)/4)*64/n-32
                    y=(j+(iy+.5)/4)*64/n-32
                    if max(abs(x)-16,0)**2+max(abs(y)-16,0)**2>16**2:continue
                    ink=any((x-k*9)**2+max(0,abs(y)-h)**2<=2.9**2 for k,h in zip(range(-2,3),(4,12,17,9,4)))
                    c=(15,41,41) if ink else (140,240,206)
                    r+=c[0];g+=c[1];bl+=c[2];a+=1
            b.extend((bl//max(1,a),g//max(1,a),r//max(1,a),round(255*a/16)))
    return pack("<IiiHHIIiiII",40,n,n*2,1,32,0,len(b),0,0,0,0)+b+bytes(((n+31)//32)*4*n)
sizes=[16,32,48,64,128]
header=pack("<HHH",0,1,len(sizes))
body=b""
for n in sizes:
    data=bitmap(n)
    header+=pack("<BBBBHHII",n,n,0,0,1,32,len(data),6+16*len(sizes)+len(body))
    body+=data
(Path(__file__).resolve().parents[1]/"App/Simon.ico").write_bytes(header+body)

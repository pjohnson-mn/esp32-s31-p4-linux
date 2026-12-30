"""Run from Windows with the same Python used for s31-put.py. Requires a trusted SSH host key."""
import argparse
import hashlib
from ipaddress import IPv4Address
from pathlib import Path
import shutil
import subprocess
import sys
import time
import urllib.request

ROOT = Path(__file__).resolve().parent
DIST = ROOT / "dist"
BIN = "/mnt/apps/s31dash"
FIND = r"""
dash_pids() {
    for f in /proc/[0-9]*/comm; do
        [ -r "$f" ] || continue
        read -r name < "$f" || continue
        [ "$name" = s31dash ] || continue
        p=${f%/comm}
        exe=$(readlink "$p/exe" 2>/dev/null) || continue
        case "$exe" in
          /mnt/apps/s31dash|"/mnt/apps/s31dash (deleted)") echo "${p##*/}" ;;
        esac
    done
}
"""
STOP = FIND + r"""
for pid in $(dash_pids); do
    echo "Stopping dashboard PID $pid"
    kill "$pid" || exit 1
done
"""
def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("board",type=IPv4Address,help="Current S31 IPv4 address")
    p.add_argument("--viewer",type=IPv4Address,help="Viewer IPv4, defaults to SSH client as seen on S31")
    p.add_argument("--replace",action="store_true",help="Replace this dashboard's two installed files")
    p.add_argument("--action",choices=["install","start","stop","status","restart"],default="install")
    a=p.parse_args()
    ssh=shutil.which("ssh")
    if not ssh:
        p.error("OpenSSH client not found")
    board=str(a.board)
    def remote(script):
        subprocess.run([ssh,"-T","-o","StrictHostKeyChecking=yes","-o","ConnectTimeout=20",
                        "root@"+board,script],check=True)
    if a.action=="stop":
        remote(STOP)
        return
    if a.action=="status":
        remote(FIND+'\npids=$(dash_pids)\nif [ -n "$pids" ]; then echo "Dashboard PID $pids"; else echo "Dashboard stopped"; fi')
        return
    if a.action=="install":
        files=[("s31.html.gz","www"),("s31dash","apps")]
        if not (DIST/"SHA256SUMS").is_file():
            p.error("Missing dist/SHA256SUMS. Run bash build.sh in WSL first.")
        expected=(DIST/"SHA256SUMS").read_text().splitlines()
        for name,_ in files:
            path=DIST/name
            data=path.read_bytes()
            if hashlib.sha256(data).hexdigest()+"  "+name not in expected:
                p.error("Checksum mismatch in "+name)
            if name=="s31dash" and (data[:6]!=b"\x7fELF\x01\x01" or data[18:20]!=b"\xf3\x00"):
                p.error("Expected ELF32 little-endian RISC-V")
        print("Two uploads and one SSH start. Password login may prompt three times.",flush=True)
        for name,folder in files:
            cmd=[sys.executable,str(ROOT/"s31-put.py"),str(DIST/name),"--host",board,"--dir",folder]
            if a.replace:
                cmd.append("--replace")
            subprocess.run(cmd,check=True)
    client=str(a.viewer) if a.viewer else '"${SSH_CONNECTION%% *}"'
    script='viewer='+client+'\n'+r"""
[ -n "$viewer" ] || { echo 'No SSH_CONNECTION. Specify --viewer and --action start.'; exit 1; }
[ -s /mnt/www/s31.html.gz ] && [ -s /mnt/apps/s31dash ] || { echo "Dashboard files missing"; exit 1; }
chmod 700 /mnt/apps/s31dash || exit 1
"""
    if a.action=="restart" or (a.action=="install" and a.replace):
        script+=STOP+'\nsleep 1\n'
    script+=f'\nexec {BIN} {board} "$viewer" --daemon\n'
    remote(script)
    url="http://"+board+":8080/"
    if not a.viewer:
        opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
        for _ in range(3):
            try:
                with opener.open(url+"health",timeout=3) as r:
                    if r.read(10)==b"ok\n":
                        print("Health check passed. Open "+url)
                        return
            except OSError:
                time.sleep(1)
        print("No health reply. Check the viewer IP, route and TCP 8080. Use --action status.")
        return 1
    print("On the selected viewer, open "+url)
if __name__=='__main__':
    try:
        sys.exit(main())
    except subprocess.CalledProcessError as e:
        sys.exit("SSH or upload failed (exit %d). Check the message above. No storage was formatted."%e.returncode)
    except OSError as e:
        sys.exit(str(e))

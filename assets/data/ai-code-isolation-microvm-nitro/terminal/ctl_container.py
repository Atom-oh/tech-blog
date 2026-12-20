"""Same timing as container/bench.py and container/pause.py, for the recording."""
import subprocess, sys, time
import requests
U = "http://127.0.0.1:18080/"
def wait200():
    while True:
        try:
            if requests.get(U, timeout=1).status_code == 200:
                return
        except requests.RequestException:
            pass
        time.sleep(0.01)
if sys.argv[1] == "run":
    t0 = time.time()
    subprocess.run(["docker", "run", "-d", "--rm", "--name", "rec-c", "-p", "127.0.0.1:18080:8080", "tbri-probe"], check=True, capture_output=True)
    wait200(); print(f"docker run → 첫 HTTP 200: {time.time() - t0:.2f}s")
elif sys.argv[1] == "unpause":
    subprocess.run(["docker", "pause", "rec-c"], check=True, capture_output=True)
    t0 = time.time(); subprocess.run(["docker", "unpause", "rec-c"], check=True, capture_output=True)
    wait200(); print(f"docker unpause → 첫 HTTP 200: {time.time() - t0:.2f}s")

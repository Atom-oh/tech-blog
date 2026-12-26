"""두 tar에서 달라진 파일과 수정 시각을 센다.  compare_tar.py <옛 tar> <새 tar>"""
import hashlib, json, sys, tarfile


def entries(path):
    out = {}
    with tarfile.open(path) as tar:
        for m in tar:
            body = hashlib.sha256(tar.extractfile(m).read()).digest() if m.isfile() else m.linkname
            out[m.name.partition("/")[2]] = (m.isfile(), body, m.mtime)      # 맨 앞 폴더 이름에는 판 번호가 있어 뗀다
    return out


old, new = entries(sys.argv[1]), entries(sys.argv[2])
both = old.keys() & new.keys()
files = [n for n in new if new[n][0]]
print(json.dumps({"new_entries": len(new), "new_files": len(files), "in_both": len(both),
                  "added_files": sum(n not in old for n in files), "changed_files": sum(n in old and old[n][1] != new[n][1] for n in files),
                  "mtime_changed_in_both": sum(old[n][2] != new[n][2] for n in both)}))

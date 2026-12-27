// ECH(첫 메시지의 이름을 암호화하는 기능)를 켠 TLS 연결 한 번. 사용법: ech <출발 IP> <목적지 IP> <안쪽 이름> <ECH 설정 base64, 없으면 ->
package main

import (
	"crypto/tls"
	"encoding/base64"
	"encoding/json"
	"net"
	"os"
	"time"
)

func main() {
	a := os.Args
	r := map[string]any{"src": a[1], "ip": a[2], "inner": a[3], "t": time.Now().UTC().Format(time.RFC3339Nano)}
	defer func() { json.NewEncoder(os.Stdout).Encode(r) }()
	c := &tls.Config{ServerName: a[3], MinVersion: tls.VersionTLS13}
	if a[4] != "-" {
		l, err := base64.StdEncoding.DecodeString(a[4])
		if err != nil {
			r["out"], r["err"] = "error", err.Error()
			return
		}
		c.EncryptedClientHelloConfigList = l
	}
	d := net.Dialer{Timeout: 5 * time.Second, LocalAddr: &net.TCPAddr{IP: net.ParseIP(a[1])}}
	n, err := d.Dial("tcp", a[2]+":443")
	if err != nil {
		r["out"], r["err"] = "blocked-syn", err.Error()
		return
	}
	defer n.Close()
	r["port"] = n.LocalAddr().(*net.TCPAddr).Port
	n.SetDeadline(time.Now().Add(5 * time.Second))
	t := tls.Client(n, c)
	if err := t.Handshake(); err != nil {
		r["out"], r["err"] = "blocked-hello", err.Error()
		return
	}
	s := t.ConnectionState()
	r["out"], r["ech_accepted"], r["cert"] = "reached", s.ECHAccepted, s.PeerCertificates[0].Subject.CommonName
}

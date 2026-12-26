package main

import (
	"bytes"
	"compress/gzip"
	"encoding/json"
	"flag"
	"fmt"
	"math/rand/v2"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"sort"
	"strconv"
	"strings"
	"sync"
	"time"
)

type order struct {
	ID       int      `json:"id"`
	Customer string   `json:"customer"`
	Total    float64  `json:"total"`
	Status   string   `json:"status"`
	Items    []string `json:"items"`
}

const catalogSize = 100_000

var catalog []order

func buildCatalog() {
	r := rand.New(rand.NewPCG(1, 2)) // same data on every server
	catalog = make([]order, catalogSize)
	for i := range catalog {
		items := make([]string, 1+r.IntN(4))
		for j := range items {
			items[j] = fmt.Sprintf("sku-%06d", r.IntN(1_000_000))
		}
		catalog[i] = order{i, fmt.Sprintf("customer-%05d", r.IntN(50_000)), float64(r.IntN(10_000_000)) / 100, []string{"paid", "packed", "shipped"}[r.IntN(3)], items}
	}
}

var gz = sync.Pool{New: func() any { w, _ := gzip.NewWriterLevel(nil, gzip.BestSpeed); return w }}

// page is the work of one request: pick n orders, sort them, encode as JSON, compress.
func page(start, n int, out *bytes.Buffer) {
	rows := make([]order, n)
	for i := range rows {
		rows[i] = catalog[(start+i*37)%catalogSize]
	}
	sort.Slice(rows, func(a, b int) bool { return rows[a].Total > rows[b].Total })
	w := gz.Get().(*gzip.Writer)
	w.Reset(out)
	check(json.NewEncoder(w).Encode(rows))
	check(w.Close())
	gz.Put(w)
}

func serve(args []string, app bool) {
	fs := flag.NewFlagSet("serve", flag.ExitOnError)
	addr := fs.String("addr", ":8080", "listen address")
	ready := fs.String("ready", "/run/loadlab-ready", "/ready answers 200 when this file exists")
	fs.Parse(args)
	mux := http.NewServeMux()
	mux.HandleFunc("/stat", func(w http.ResponseWriter, _ *http.Request) { json.NewEncoder(w).Encode(readStat()) })
	if app {
		buildCatalog()
		mux.HandleFunc("/healthz", func(w http.ResponseWriter, _ *http.Request) { fmt.Fprintln(w, "ok") })
		mux.HandleFunc("/ready", func(w http.ResponseWriter, _ *http.Request) {
			b, err := os.ReadFile(*ready)
			if err != nil {
				http.Error(w, "not yet", http.StatusServiceUnavailable)
				return
			}
			w.Write(b)
		})
		mux.HandleFunc("/orders", func(w http.ResponseWriter, r *http.Request) {
			start, _ := strconv.Atoi(r.FormValue("start"))
			n, err := strconv.Atoi(r.FormValue("n"))
			if err != nil || n < 1 || n > 5000 || start < 0 {
				http.Error(w, "bad request", http.StatusBadRequest)
				return
			}
			var b bytes.Buffer
			page(start, n, &b)
			h := w.Header()
			h.Set("Content-Type", "application/json")
			h.Set("Content-Encoding", "gzip")
			h.Set("Content-Length", strconv.Itoa(b.Len()))
			w.Write(b.Bytes())
		})
	}
	fmt.Println(time.Now().UTC().Format(time.RFC3339Nano), "listening on", *addr)
	check(http.ListenAndServe(*addr, mux))
}

type stat struct {
	Time  float64             `json:"time"`
	CPU   map[string][]uint64 `json:"cpu"`   // /proc/stat: user nice system idle iowait irq softirq steal
	Procs map[string]uint64   `json:"procs"` // CPU ticks by process name
	ENA   map[string]uint64   `json:"ena"`   // times the network card hit an instance allowance
}

func readStat() stat {
	s := stat{Time: float64(time.Now().UnixNano()) / 1e9, CPU: map[string][]uint64{}, Procs: map[string]uint64{}, ENA: map[string]uint64{}}
	b, _ := os.ReadFile("/proc/stat")
	for _, l := range strings.Split(string(b), "\n") {
		f := strings.Fields(l)
		if len(f) > 8 && strings.HasPrefix(f[0], "cpu") {
			v := make([]uint64, 8)
			for i := range v {
				v[i], _ = strconv.ParseUint(f[i+1], 10, 64)
			}
			s.CPU[f[0]] = v
		}
	}
	files, _ := filepath.Glob("/proc/[0-9]*/stat")
	for _, p := range files {
		b, err := os.ReadFile(p)
		if err != nil {
			continue
		}
		t := string(b)
		i, j := strings.IndexByte(t, '('), strings.LastIndexByte(t, ')')
		if i < 0 || j < i {
			continue
		}
		f := strings.Fields(t[j+1:])
		if len(f) < 13 {
			continue
		}
		u, _ := strconv.ParseUint(f[11], 10, 64)
		k, _ := strconv.ParseUint(f[12], 10, 64)
		if u+k > 0 {
			s.Procs[t[i+1:j]] += u + k
		}
	}
	nics, _ := filepath.Glob("/sys/class/net/e*")
	for _, n := range nics {
		o, _ := exec.Command("ethtool", "-S", filepath.Base(n)).Output()
		for _, l := range strings.Split(string(o), "\n") {
			if k, v, ok := strings.Cut(strings.TrimSpace(l), ": "); ok && strings.HasSuffix(k, "_allowance_exceeded") {
				x, _ := strconv.ParseUint(v, 10, 64)
				s.ENA[k] += x
			}
		}
	}
	return s
}

// bench runs the same work on one thread and prints how many pages it finished per second.
func bench(args []string) {
	fs := flag.NewFlagSet("bench", flag.ExitOnError)
	d := fs.Duration("t", 5*time.Second, "duration")
	fs.Parse(args)
	runtime.GOMAXPROCS(1)
	buildCatalog()
	var b bytes.Buffer
	n, start := 0, time.Now()
	for time.Since(start) < *d {
		b.Reset()
		page(n*101%catalogSize, 300, &b)
		n++
	}
	fmt.Printf("%.0f\n", float64(n)/time.Since(start).Seconds())
}

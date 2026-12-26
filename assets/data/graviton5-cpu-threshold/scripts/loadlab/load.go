package main

import (
	"bufio"
	"encoding/json"
	"flag"
	"fmt"
	"io"
	"math"
	"math/rand/v2"
	"net/http"
	"os"
	"runtime"
	"runtime/debug"
	"slices"
	"strconv"
	"strings"
	"sync"
	"sync/atomic"
	"syscall"
	"time"
)

type window struct {
	Start float64 `json:"start"`
	Rate  float64 `json:"rate"`
	P50   float64 `json:"p50_ms"`
	P99   float64 `json:"p99_ms"`
}

type result struct {
	Mode    string   `json:"mode"`
	Offered float64  `json:"offered_rps"`
	Done    float64  `json:"done_rps"`
	N       int      `json:"n"`
	Errors  int64    `json:"errors"`
	Mean    float64  `json:"mean_ms"`
	P50     float64  `json:"p50_ms"`
	P90     float64  `json:"p90_ms"`
	P99     float64  `json:"p99_ms"`
	P999    float64  `json:"p999_ms"`
	Max     float64  `json:"max_ms"`
	LagP50  float64  `json:"lag_p50_ms"`
	LagP99  float64  `json:"lag_p99_ms"`
	Windows []window `json:"windows,omitempty"`
}

// sample times are seconds from the start of the run. sched is when the request should have been sent.
type sample struct{ sched, sent, end float64 }

func pct(v []float64, p float64) float64 { // v is sorted; nearest rank
	if len(v) == 0 {
		return 0
	}
	i := int(math.Ceil(p*float64(len(v)))) - 1
	return v[max(0, min(i, len(v)-1))]
}

func summarize(s []sample, from, to, win float64) result {
	var lat, lag []float64
	done, sum := 0, 0.0
	for _, x := range s {
		if x.end >= from && x.end < to {
			done++
		}
		if x.sched < from || x.sched >= to {
			continue
		}
		l := (x.end - x.sched) * 1e3 // from the scheduled time, not from the time it was really sent
		lat = append(lat, l)
		lag = append(lag, (x.sent-x.sched)*1e3)
		sum += l
	}
	slices.Sort(lat)
	slices.Sort(lag)
	r := result{N: len(lat), Offered: float64(len(lat)) / (to - from), Done: float64(done) / (to - from), P50: pct(lat, .5), P90: pct(lat, .9), P99: pct(lat, .99), P999: pct(lat, .999), Max: pct(lat, 1), LagP50: pct(lag, .5), LagP99: pct(lag, .99)}
	if len(lat) > 0 {
		r.Mean = sum / float64(len(lat))
	}
	for a := from; win > 0 && a < to; a += win {
		var w []float64
		for _, x := range s {
			if x.sched >= a && x.sched < a+win {
				w = append(w, (x.end-x.sched)*1e3)
			}
		}
		slices.Sort(w)
		r.Windows = append(r.Windows, window{a, float64(len(w)) / win, pct(w, .5), pct(w, .99)})
	}
	return r
}

func load(args []string) {
	fs := flag.NewFlagSet("load", flag.ExitOnError)
	url := fs.String("url", "", "base URL, or a full URL with -raw")
	raw := fs.Bool("raw", false, "request -url as it is (your own service)")
	rate := fs.Float64("rate", 0, "requests per second at the start; 0 means closed loop")
	grow := fs.Float64("grow", 0, "add this share of the starting rate every minute, e.g. 0.05")
	conns := fs.Int("conns", 64, "maximum connections; in closed loop, the number of clients")
	warm := fs.Duration("warm", 10*time.Second, "warm-up, not counted")
	dur := fs.Duration("t", 60*time.Second, "measured time")
	win := fs.Duration("window", 0, "also report percentiles per window")
	small := fs.Int("small", 300, "orders in 90% of the requests")
	big := fs.Int("big", 1200, "orders in 10% of the requests")
	fs.Parse(args)
	// With one P per vCPU, a sender asleep in nanosleep keeps its P for a while, and the request it just started waits
	// for a free one: 1 to 3 ms late at p99 on a generator that was 80% idle. More Ps than sleeping threads fixes it.
	runtime.GOMAXPROCS(32)
	debug.SetGCPercent(400)
	tr := &http.Transport{MaxConnsPerHost: *conns, MaxIdleConnsPerHost: *conns, DisableCompression: true}
	client := &http.Client{Transport: tr, Timeout: 15 * time.Second}
	var errs atomic.Int64
	call := func() {
		u := *url
		if !*raw {
			n := *small
			if rand.IntN(10) == 0 {
				n = *big
			}
			u = fmt.Sprintf("%s/orders?start=%d&n=%d", *url, rand.IntN(catalogSize), n)
		}
		resp, err := client.Get(u)
		if err != nil {
			errs.Add(1)
			return
		}
		io.Copy(io.Discard, resp.Body)
		resp.Body.Close()
		if resp.StatusCode != 200 {
			errs.Add(1)
		}
	}
	total := (*warm + *dur).Seconds()
	t0 := time.Now()
	at := func() float64 { return time.Since(t0).Seconds() }
	var mu sync.Mutex
	var all []sample
	var wg sync.WaitGroup
	if *rate <= 0 { // closed loop: every client waits for its answer before asking again
		for range *conns {
			wg.Add(1)
			go func() {
				defer wg.Done()
				var mine []sample
				for at() < total {
					a := at()
					call()
					mine = append(mine, sample{a, a, at()})
				}
				mu.Lock()
				all = append(all, mine...)
				mu.Unlock()
			}()
		}
	} else { // open loop: send times are decided in advance (Poisson) and never wait for answers
		const senders = 4 // independent Poisson streams add up to one Poisson stream
		for range senders {
			wg.Add(1)
			go func() {
				defer wg.Done()
				runtime.LockOSThread()
				var in sync.WaitGroup
				var lock sync.Mutex
				var mine []sample
				next := 0.0
				for {
					r := *rate / senders * (1 + *grow*max(0, next-warm.Seconds())/60)
					next += rand.ExpFloat64() / r
					if next >= total {
						break
					}
					if d := next - at(); d > 0 {
						ts := syscall.NsecToTimespec(int64(d * 1e9))
						syscall.Nanosleep(&ts, nil)
					}
					in.Add(1)
					go func(sched float64) {
						defer in.Done()
						sent := at()
						call()
						s := sample{sched, sent, at()}
						lock.Lock()
						mine = append(mine, s)
						lock.Unlock()
					}(next)
				}
				in.Wait()
				mu.Lock()
				all = append(all, mine...)
				mu.Unlock()
			}()
		}
	}
	wg.Wait()
	r := summarize(all, warm.Seconds(), total, win.Seconds())
	r.Mode, r.Errors = "open", errs.Load()
	if *rate <= 0 {
		r.Mode = "closed"
	}
	check(json.NewEncoder(os.Stdout).Encode(r))
}

// pglog reads pgbench --log files. With --rate the third column already counts from the scheduled start
// and the last column is schedule_lag.
func pglog(args []string) {
	fs := flag.NewFlagSet("pglog", flag.ExitOnError)
	from := fs.Float64("from", 0, "epoch seconds")
	to := fs.Float64("to", 0, "epoch seconds")
	fs.Parse(args)
	var all []sample
	for _, p := range fs.Args() {
		f, err := os.Open(p)
		check(err)
		sc := bufio.NewScanner(f)
		for sc.Scan() {
			c := strings.Fields(sc.Text())
			if len(c) < 6 {
				continue
			}
			us, e1 := strconv.ParseFloat(c[2], 64)
			sec, e2 := strconv.ParseFloat(c[4], 64)
			usec, e3 := strconv.ParseFloat(c[5], 64)
			if e1 != nil || e2 != nil || e3 != nil {
				check(fmt.Errorf("unexpected line in %s: %s", p, sc.Text()))
			}
			lag := 0.0
			if len(c) > 6 {
				lag, _ = strconv.ParseFloat(c[6], 64)
			}
			end := sec - *from + usec/1e6
			all = append(all, sample{end - us/1e6, end - us/1e6 + lag/1e6, end})
		}
		check(sc.Err())
		f.Close()
	}
	r := summarize(all, 0, *to-*from, 0)
	r.Mode = "pgbench"
	check(json.NewEncoder(os.Stdout).Encode(r))
}

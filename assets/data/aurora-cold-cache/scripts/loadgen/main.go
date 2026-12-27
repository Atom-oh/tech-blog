// loadgen sends requests to an Aurora PostgreSQL cluster at a FIXED rate (open loop) and keeps going through a failover.
//
// Every latency is measured from the moment a request was DUE, not from the moment it was sent, so a slow database cannot
// make the numbers look better by slowing the load down. A request that has waited longer than -expire is counted as failed
// and never sent, so requests that piled up while the database was away do not pollute the "cold cache" part.
//
// The app connections ignore DNS: both instance addresses are resolved once at the start and a prober asks both nodes
// "are you the writer?" all the time. DNS is watched separately (-cluster), so the three waits can be told apart:
// the write outage, the wait for the cluster endpoint, and the slow time after that.
//
// Logins use IAM authentication: a short-lived token is signed locally for every new connection. Output: one JSON object per line (kinds: sec, sample, node, dns, hb, pool, meta).
package main

import (
	"bufio"
	"context"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"log"
	"math"
	"math/rand/v2"
	"net"
	"os"
	"runtime"
	"strconv"
	"strings"
	"sync"
	"sync/atomic"
	"syscall"
	"time"

	"github.com/aws/aws-sdk-go-v2/aws"
	"github.com/aws/aws-sdk-go-v2/config"
	"github.com/aws/aws-sdk-go-v2/feature/rds/auth"
	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgconn"
)

var (
	nodes     = flag.String("nodes", "", "two instance endpoints, comma separated")
	cluster   = flag.String("cluster", "", "cluster (writer) endpoint, only watched and used by the second heartbeat")
	rps       = flag.Int("rps", 2000, "requests per second on the writer")
	conns     = flag.Int("conns", 64, "app connections to the writer")
	rows      = flag.Int64("rows", 8200000, "ids are drawn uniformly from 1..rows")
	keys      = flag.Int("keys", 8, "rows read by one read request")
	writes    = flag.Float64("writes", 0.05, "share of requests that update one row instead")
	rrps      = flag.Int("reader-rps", 0, "requests per second sent to whichever node is the reader")
	rtable    = flag.String("reader-table", "orders", "table the reader load reads")
	dur       = flag.Duration("dur", time.Minute, "how long to run")
	expire    = flag.Duration("expire", time.Second, "a request not sent this long after it was due counts as failed")
	resolver  = flag.String("resolver", "169.254.169.253:53", "DNS server asked directly, so no local cache is involved")
	selectOne = flag.Bool("null", false, "send SELECT 1 instead: how much can the load generator itself do?")
	outPath   = flag.String("out", "out.jsonl", "result file")
)

var (
	awsCfg aws.Config
	start  time.Time
	outMu  sync.Mutex
	outW   *bufio.Writer
	ips    [2]string
	writer atomic.Int32 // index of the node that says it is the writer, -1 when none does
	reader atomic.Int32
	began  [2]atomic.Int64 // when the node last started, while it says it is the writer
)

func since(t time.Time) float64 { return math.Round(t.Sub(start).Seconds()*1000) / 1000 }

func emit(kind string, at time.Time, m map[string]any) {
	m["k"], m["t"] = kind, since(at)
	b, _ := json.Marshal(m)
	outMu.Lock()
	outW.Write(b)
	outW.WriteByte('\n')
	outMu.Unlock()
}

func dbConfig(host, ip string) *pgx.ConnConfig {
	c, err := pgx.ParseConfig(fmt.Sprintf("host=%s port=5432 user=lab_app dbname=lab sslmode=require connect_timeout=2", host))
	if err != nil {
		log.Fatal(err)
	}
	if c.Password, err = auth.BuildAuthToken(context.Background(), host+":5432", awsCfg.Region, "lab_app", awsCfg.Credentials); err != nil {
		log.Print(err)
	}
	if ip != "" {
		c.LookupFunc = func(context.Context, string) ([]string, error) { return []string{ip}, nil }
	} else {
		c.LookupFunc = func(ctx context.Context, h string) ([]string, error) { return dns.LookupHost(ctx, h) }
	}
	return c
}

var dns = &net.Resolver{PreferGo: true, Dial: func(ctx context.Context, network, _ string) (net.Conn, error) {
	return (&net.Dialer{Timeout: 500 * time.Millisecond}).DialContext(ctx, "udp", *resolver)
}}

func class(err error) string {
	var pe *pgconn.PgError
	switch {
	case errors.As(err, &pe):
		return "sql-" + pe.Code // 25006 = the node is read only
	case errors.Is(err, context.DeadlineExceeded):
		return "timeout"
	}
	var ce *pgconn.ConnectError
	if errors.As(err, &ce) {
		return "connect"
	}
	return "conn-lost"
}

// ---- latency histogram: 2% wide buckets, so buckets of several seconds can be added up later ----

type hist map[int]int

const step = 1.02

func (h hist) add(d time.Duration) { h[int(math.Log(math.Max(float64(d)/1e3, 1))/math.Log(step))]++ } // microseconds
func (h hist) q(p float64) float64 { // milliseconds
	n, lo, hi := 0, math.MaxInt, 0
	for b, c := range h {
		n += c
		lo, hi = min(lo, b), max(hi, b)
	}
	if n == 0 {
		return -1
	}
	want := int(math.Ceil(p * float64(n)))
	for b := lo; b <= hi; b++ {
		if want -= h[b]; want <= 0 {
			return math.Round(math.Pow(step, float64(b)+.5)) / 1000
		}
	}
	return -1
}

type second struct {
	due, ok       int
	read, wr, svc hist
	errs          map[string]int
	lag           time.Duration // how late the generator itself was
}

type stats struct {
	sync.Mutex
	m map[int]*second
}

func (s *stats) at(due time.Time) *second { // caller holds the lock
	i := int(due.Sub(start).Seconds())
	x := s.m[i]
	if x == nil {
		x = &second{read: hist{}, wr: hist{}, svc: hist{}, errs: map[string]int{}}
		s.m[i] = x
	}
	return x
}

// ---- a fixed-rate stream of requests to one role ----

type stream struct {
	name      string
	target    *atomic.Int32
	table     string
	writes    float64
	st        stats
	ch        chan time.Time
	connected atomic.Int32
}

func (s *stream) run(ctx context.Context, rate, n int) {
	s.st.m = map[int]*second{}
	s.ch = make(chan time.Time, rate*3)
	for i := 0; i < n; i++ {
		go s.worker(ctx)
	}
	for s.connected.Load() < int32(n) && ctx.Err() == nil {
		time.Sleep(10 * time.Millisecond)
	}
	runtime.LockOSThread()
	base := start
	for i := 0; ctx.Err() == nil; {
		now := time.Now()
		for ; ; i++ {
			due := base.Add(time.Duration(float64(i) / float64(rate) * 1e9))
			if due.After(now) {
				break
			}
			if now.Sub(due) > 5*time.Second { // only at the very start
				continue
			}
			s.st.Lock()
			x := s.st.at(due)
			x.due++
			x.lag = max(x.lag, now.Sub(due))
			select {
			case s.ch <- due:
			default:
				x.errs["expired"]++
			}
			s.st.Unlock()
		}
		syscall.Nanosleep(&syscall.Timespec{Nsec: 100_000}, nil) // time.Sleep wakes up to 1 ms late here
	}
}

func (s *stream) fail(due time.Time, why string) {
	s.st.Lock()
	s.st.at(due).errs[why]++
	s.st.Unlock()
}

func (s *stream) worker(ctx context.Context) {
	var c *pgx.Conn
	var on int32
	read := fmt.Sprintf("SELECT sum(amount) FROM %s WHERE id = ANY($1)", s.table)
	for ctx.Err() == nil {
		for c == nil && ctx.Err() == nil {
			on = s.target.Load()
			if on < 0 {
				time.Sleep(5 * time.Millisecond)
				continue
			}
			cc, err := pgx.ConnectConfig(ctx, dbConfig(strings.Split(*nodes, ",")[on], ips[on]))
			if err != nil {
				time.Sleep(50 * time.Millisecond)
				continue
			}
			c = cc
			emit("pool", time.Now(), map[string]any{"s": s.name, "n": s.connected.Add(1), "node": on})
		}
		drop := func() {
			go c.Close(context.Background())
			c = nil
			emit("pool", time.Now(), map[string]any{"s": s.name, "n": s.connected.Add(-1), "node": on})
		}
		var due time.Time
		select {
		case <-ctx.Done():
			continue
		case due = <-s.ch:
		}
		if time.Since(due) > *expire {
			s.fail(due, "expired")
			continue
		}
		isWrite := rand.Float64() < s.writes
		sent := time.Now()
		q, cancel := context.WithTimeout(ctx, 2*time.Second)
		var err error
		switch {
		case *selectOne:
			var one int
			err = c.QueryRow(q, "SELECT 1").Scan(&one)
		case isWrite:
			_, err = c.Exec(q, "UPDATE orders SET status = status + 1, updated = now() WHERE id = $1", 1+rand.Int64N(*rows))
		default:
			ids := make([]int64, *keys)
			for i := range ids {
				ids[i] = 1 + rand.Int64N(*rows)
			}
			var sum *int64
			err = c.QueryRow(q, read, ids).Scan(&sum)
		}
		cancel()
		done := time.Now()
		if err != nil {
			if ctx.Err() == nil {
				s.fail(due, class(err))
			}
			drop()
			continue
		}
		s.st.Lock()
		x := s.st.at(due)
		x.ok++
		if isWrite {
			x.wr.add(done.Sub(due))
		} else {
			x.read.add(done.Sub(due))
			x.svc.add(done.Sub(sent))
		}
		s.st.Unlock()
		if on != s.target.Load() && s.target.Load() >= 0 { // the role moved to the other node
			drop()
		}
	}
}

func (s *stream) flush(upTo int) {
	s.st.Lock()
	defer s.st.Unlock()
	for i := 0; i <= upTo; i++ {
		x := s.st.m[i]
		if x == nil {
			continue
		}
		emit("sec", start.Add(time.Duration(i)*time.Second), map[string]any{"s": s.name, "due": x.due, "ok": x.ok, "err": x.errs,
			"p50": x.read.q(.5), "p99": x.read.q(.99), "svc50": x.svc.q(.5), "svc99": x.svc.q(.99), "w50": x.wr.q(.5), "w99": x.wr.q(.99),
			"lag_ms": float64(x.lag.Microseconds()) / 1000, "h": x.read})
		delete(s.st.m, i)
	}
}

// ---- who is the writer? ask both nodes all the time ----

func probe(ctx context.Context, i int) {
	last := ""
	for ctx.Err() == nil {
		c, err := pgx.ConnectConfig(ctx, dbConfig(strings.Split(*nodes, ",")[i], ips[i]))
		state := "down"
		for err == nil && ctx.Err() == nil {
			q, cancel := context.WithTimeout(ctx, time.Second)
			var rec bool
			var up time.Time
			err = c.QueryRow(q, "SELECT pg_is_in_recovery(), pg_postmaster_start_time()").Scan(&rec, &up)
			cancel()
			if err != nil {
				break
			}
			state = "writer"
			if rec {
				state = "reader"
				began[i].Store(0)
				reader.Store(int32(i))
				writer.CompareAndSwap(int32(i), -1)
			} else {
				// For a moment after a failover BOTH nodes may say "writer". The one that started later is the new one.
				began[i].Store(up.UnixNano())
				if began[1-i].Load() < up.UnixNano() {
					writer.Store(int32(i))
				} else {
					state = "old writer"
				}
				reader.CompareAndSwap(int32(i), -1)
			}
			if state != last {
				emit("node", time.Now(), map[string]any{"node": i, "state": state, "started": since(up)})
				last = state
			}
			time.Sleep(50 * time.Millisecond)
		}
		if ctx.Err() != nil {
			return
		}
		if last != "down" {
			emit("node", time.Now(), map[string]any{"node": i, "state": "down", "why": class(err)})
			last = "down"
		}
		began[i].Store(0)
		writer.CompareAndSwap(int32(i), -1)
		reader.CompareAndSwap(int32(i), -1)
		if c != nil {
			go c.Close(context.Background())
		}
		time.Sleep(50 * time.Millisecond)
	}
}

// ---- heartbeat: one INSERT every 100 ms. via="direct" follows the prober, via="endpoint" resolves the cluster name on every reconnect ----

func heartbeat(ctx context.Context, via string) {
	var c *pgx.Conn
	last := ""
	tick := time.NewTicker(100 * time.Millisecond)
	for ctx.Err() == nil {
		<-tick.C
		at := time.Now()
		var err error
		if c == nil {
			q, cancel := context.WithTimeout(ctx, 2*time.Second)
			if via == "endpoint" {
				c, err = pgx.ConnectConfig(q, dbConfig(*cluster, ""))
			} else if w := writer.Load(); w >= 0 {
				c, err = pgx.ConnectConfig(q, dbConfig(strings.Split(*nodes, ",")[w], ips[w]))
			} else {
				err = errors.New("no writer")
			}
			cancel()
		}
		if err == nil {
			q, cancel := context.WithTimeout(ctx, 300*time.Millisecond)
			_, err = c.Exec(q, "INSERT INTO heartbeat(via) VALUES ($1)", via)
			cancel()
		}
		state := "ok"
		if err != nil {
			state = class(err)
			if c != nil {
				go c.Close(context.Background())
			}
			c = nil
		}
		if state != last && ctx.Err() == nil { // the first failure, every change of reason, and the first success
			emit("hb", time.Now(), map[string]any{"via": via, "state": state, "sent": since(at)})
			last = state
		}
	}
}

func watchDNS(ctx context.Context) {
	last := ""
	for ctx.Err() == nil {
		q, cancel := context.WithTimeout(ctx, time.Second)
		a, err := dns.LookupHost(q, *cluster)
		cancel()
		now := "error"
		if err == nil && len(a) > 0 {
			now = "other"
			for i := range ips {
				if a[0] == ips[i] {
					now = strconv.Itoa(i)
				}
			}
		}
		if now != last {
			emit("dns", time.Now(), map[string]any{"node": now})
			last = now
		}
		time.Sleep(200 * time.Millisecond)
	}
}

// ---- once a second: cache counters of the current writer, and CPU of this machine ----

func cpu() (busy, total float64) {
	b, _ := os.ReadFile("/proc/stat")
	for i, f := range strings.Fields(strings.SplitN(string(b), "\n", 2)[0])[1:9] {
		v, _ := strconv.ParseFloat(f, 64)
		total += v
		if i != 3 && i != 4 {
			busy += v
		}
	}
	return
}

func sample(ctx context.Context) {
	var c *pgx.Conn
	var on int32 = -1
	b0, t0 := cpu()
	tick := time.NewTicker(time.Second)
	for n := 0; ctx.Err() == nil; n++ {
		<-tick.C
		b1, t1 := cpu()
		m := map[string]any{"cpu": math.Round(1000*(b1-b0)/(t1-t0)) / 10}
		b0, t0 = b1, t1
		w := writer.Load()
		if c != nil && w != on {
			go c.Close(context.Background())
			c = nil
		}
		if c == nil && w >= 0 {
			on = w
			q, cancel := context.WithTimeout(ctx, 2*time.Second)
			c, _ = pgx.ConnectConfig(q, dbConfig(strings.Split(*nodes, ",")[w], ips[w]))
			cancel()
		}
		if c != nil {
			var hit, miss, th, tm int64
			q, cancel := context.WithTimeout(ctx, 2*time.Second)
			err := c.QueryRow(q, `SELECT d.blks_hit, d.blks_read, t.heap_blks_hit, t.heap_blks_read FROM pg_stat_database d, pg_statio_user_tables t
				WHERE d.datname = current_database() AND t.relname = 'orders'`).Scan(&hit, &miss, &th, &tm)
			cancel()
			if err != nil {
				go c.Close(context.Background())
				c = nil
			} else {
				m["node"], m["hit"], m["read"], m["thit"], m["tread"] = w, hit, miss, th, tm
			}
		}
		emit("sample", time.Now(), m)
	}
}

func main() {
	flag.Parse()
	f, err := os.Create(*outPath)
	if err != nil {
		log.Fatal(err)
	}
	outW = bufio.NewWriterSize(f, 1<<20)
	if awsCfg, err = config.LoadDefaultConfig(context.Background()); err != nil {
		log.Fatal(err)
	}
	writer.Store(-1)
	reader.Store(-1)
	start = time.Now()
	for i, h := range strings.Split(*nodes, ",") {
		a, err := dns.LookupHost(context.Background(), h)
		if err != nil {
			log.Fatal(err)
		}
		ips[i] = a[0]
	}
	ctx, cancel := context.WithTimeout(context.Background(), *dur+2*time.Second)
	defer cancel()
	for i := range ips {
		go probe(ctx, i)
	}
	for writer.Load() < 0 {
		time.Sleep(10 * time.Millisecond)
	}
	// Connect everything before the clock starts.
	app := &stream{name: "app", target: &writer, table: "orders", writes: *writes}
	rd := &stream{name: "reader", target: &reader, table: *rtable}
	start = time.Now().Truncate(time.Second).Add(2 * time.Second)
	emit("meta", start, map[string]any{"start": start.UTC().Format("2006-01-02T15:04:05.000Z"), "rps": *rps, "conns": *conns, "rows": *rows, "keys": *keys,
		"writes": *writes, "reader_rps": *rrps, "reader_table": *rtable, "expire_ms": expire.Milliseconds(), "writer": writer.Load(), "null": *selectOne})
	go app.run(ctx, *rps, *conns)
	if *rrps > 0 {
		go rd.run(ctx, *rrps, *conns/2)
	}
	if *cluster != "" {
		go watchDNS(ctx)
		go heartbeat(ctx, "endpoint")
	}
	go heartbeat(ctx, "direct")
	go sample(ctx)
	time.Sleep(time.Until(start))
	for s := 4; ctx.Err() == nil; s++ {
		time.Sleep(time.Until(start.Add(time.Duration(s) * time.Second)))
		app.flush(s - 4) // a request ends within expire + 2 s
		if *rrps > 0 {
			rd.flush(s - 4)
		}
		outMu.Lock()
		outW.Flush()
		outMu.Unlock()
	}
	outMu.Lock()
	outW.Flush()
	f.Close()
}

// loadlab: one small binary for the whole experiment.
//
//	loadlab serve           web workload on :8080, plus /stat, /healthz and /ready
//	loadlab stat            only /stat, for measuring your own service
//	loadlab bench           run the web work in a loop on this machine (pin it with taskset)
//	loadlab load            load generator: -rate N (open loop) or -rate 0 (closed loop)
//	loadlab pglog FILES     percentiles from pgbench --log files
package main

import (
	"fmt"
	"os"
)

func main() {
	if len(os.Args) < 2 {
		fmt.Fprintln(os.Stderr, "usage: loadlab serve|stat|bench|load|pglog [flags]")
		os.Exit(2)
	}
	cmd, args := os.Args[1], os.Args[2:]
	switch cmd {
	case "serve":
		serve(args, true)
	case "stat":
		serve(args, false)
	case "bench":
		bench(args)
	case "load":
		load(args)
	case "pglog":
		pglog(args)
	default:
		fmt.Fprintln(os.Stderr, "unknown command:", cmd)
		os.Exit(2)
	}
}

func check(err error) {
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}

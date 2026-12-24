package main

import (
	"context"
	"database/sql"
	"encoding/json"
	"fmt"
	_ "github.com/mattn/go-sqlite3"
	"log"
	"math/rand/v2"
	"net/http"
	"os"
	"sync"
	"syscall"
	"time"
)

type Event struct {
	Time           time.Time
	Level, Message string
	Status         int
	Millis         int64
}
type Lab struct {
	sync.Mutex
	db            *sql.DB
	held          []*sql.Conn
	mode          string
	release       string
	deployed      time.Time
	events        []Event
	total, failed int
	seconds       float64
}

func (l *Lab) change(mode string) error {
	l.Lock()
	defer l.Unlock()
	if mode == l.mode {
		return nil
	}
	for _, c := range l.held {
		c.Close()
	}
	l.held = nil
	if l.mode == "release" || mode == "release" {
		l.release = "v1.0"
		if mode == "release" {
			l.release = "v1.1"
		}
		l.deployed = time.Now().UTC()
	}
	l.mode = "healthy"
	if mode == "pool" {
		ctx, cancel := context.WithTimeout(context.Background(), time.Second)
		defer cancel()
		for range 4 {
			c, err := l.db.Conn(ctx)
			if err != nil {
				for _, h := range l.held {
					h.Close()
				}
				l.held = nil
				return err
			}
			l.held = append(l.held, c)
		}
	}
	l.mode = mode
	return nil
}
func reply(w http.ResponseWriter, status int, value any) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(status)
	json.NewEncoder(w).Encode(value)
}
func (l *Lab) payment(w http.ResponseWriter, r *http.Request) {
	start := time.Now()
	l.Lock()
	mode := l.mode
	l.Unlock()
	status, level, msg := 200, "INFO", "Payment authorised"
	time.Sleep(time.Duration(20+rand.IntN(50)) * time.Millisecond)
	switch mode {
	case "release":
		status, level, msg = 500, "ERROR", "Payment encoder rejected currency field"
	case "slow":
		time.Sleep(2300 * time.Millisecond)
		level, msg = "WARN", "Upstream authorisation exceeded 2s"
	default:
		ctx, cancel := context.WithTimeout(r.Context(), 180*time.Millisecond)
		defer cancel()
		var ok int
		if err := l.db.QueryRowContext(ctx, "SELECT 1").Scan(&ok); err != nil {
			status, level, msg = 503, "ERROR", "Database query failed"
			if ctx.Err() == context.DeadlineExceeded {
				msg = "Database connection timeout"
			}
		}
	}
	d := time.Since(start)
	e := Event{time.Now().UTC(), level, msg, status, d.Milliseconds()}
	l.Lock()
	l.total++
	if status >= 500 {
		l.failed++
	}
	l.seconds += d.Seconds()
	l.events = append(l.events, e)
	if len(l.events) > 80 {
		l.events = l.events[1:]
	}
	l.Unlock()
	json.NewEncoder(os.Stdout).Encode(e)
	reply(w, status, e)
}
func (l *Lab) metrics(w http.ResponseWriter, r *http.Request) {
	var u syscall.Rusage
	syscall.Getrusage(syscall.RUSAGE_SELF, &u)
	var pages, rss int64
	b, _ := os.ReadFile("/proc/self/statm")
	fmt.Sscan(string(b), &pages, &rss)
	s := l.db.Stats()
	l.Lock()
	defer l.Unlock()
	w.Header().Set("Content-Type", "text/plain; version=0.0.4")
	fmt.Fprintf(w, `payment_requests_total %d
payment_errors_total %d
payment_duration_seconds_sum %f
process_cpu_seconds_total %f
process_resident_memory_bytes %d
db_in_use %d
db_capacity %d
`, l.total, l.failed, l.seconds, float64(u.Utime.Nano()+u.Stime.Nano())/1e9, rss*int64(os.Getpagesize()), s.InUse, s.MaxOpenConnections)
}
func (l *Lab) routes() http.Handler {
	m := http.NewServeMux()
	m.HandleFunc("POST /payments", l.payment)
	m.HandleFunc("GET /metrics", l.metrics)
	m.HandleFunc("GET /health", func(w http.ResponseWriter, r *http.Request) { reply(w, 200, "alive") })
	m.HandleFunc("GET /users", func(w http.ResponseWriter, r *http.Request) { reply(w, 200, []string{"demo"}) })
	m.HandleFunc("GET /orders", func(w http.ResponseWriter, r *http.Request) { reply(w, 200, []int{101, 102}) })
	m.HandleFunc("GET /db", func(w http.ResponseWriter, r *http.Request) { reply(w, 200, l.db.Stats()) })
	m.HandleFunc("GET /logs", func(w http.ResponseWriter, r *http.Request) { l.Lock(); defer l.Unlock(); reply(w, 200, l.events) })
	m.HandleFunc("GET /deployments", func(w http.ResponseWriter, r *http.Request) {
		l.Lock()
		defer l.Unlock()
		reply(w, 200, map[string]any{"version": l.release, "at": l.deployed})
	})
	m.HandleFunc("POST /lab/{mode}", func(w http.ResponseWriter, r *http.Request) {
		if r.Header.Get("X-Lab") != "local" {
			http.Error(w, "local only", 403)
			return
		}
		mode := r.PathValue("mode")
		switch mode {
		case "healthy", "pool", "release", "slow":
		default:
			http.Error(w, "unknown", 400)
			return
		}
		if err := l.change(mode); err != nil {
			http.Error(w, "pool busy", 409)
			return
		}
		reply(w, 200, mode)
	})
	return m
}
func main() {
	db, err := sql.Open("sqlite3", ":memory:")
	if err != nil {
		log.Fatal(err)
	}
	db.SetMaxOpenConns(4)
	l := &Lab{db: db, mode: "healthy", release: "v1.0", deployed: time.Now().UTC()}
	server := http.Server{Addr: ":8080", Handler: l.routes(), ReadHeaderTimeout: 3 * time.Second}
	log.Fatal(server.ListenAndServe())
}

package main

import (
	"database/sql"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

func TestPoolRecovery(t *testing.T) {
	db, err := sql.Open("sqlite3", ":memory:")
	if err != nil {
		t.Fatal(err)
	}
	defer db.Close()
	db.SetMaxOpenConns(4)
	lab := &Lab{db: db, mode: "healthy"}
	h := lab.routes()
	call := func(method, path string, auth bool) *httptest.ResponseRecorder {
		r := httptest.NewRequest(method, path, nil)
		if auth {
			r.Header.Set("X-Lab", "local")
		}
		w := httptest.NewRecorder()
		h.ServeHTTP(w, r)
		return w
	}
	if call("POST", "/lab/pool", false).Code != 403 {
		t.Fatal("missing local header accepted")
	}
	for _, tc := range []struct {
		mode string
		want int
	}{{"pool", 503}, {"healthy", 200}, {"release", 500}, {"healthy", 200}} {
		if call(http.MethodPost, "/lab/"+tc.mode, true).Code != 200 {
			t.Fatal(tc.mode)
		}
		if got := call("POST", "/payments", false).Code; got != tc.want {
			t.Fatalf("%s: got %d", tc.mode, got)
		}
	}
	if db.Stats().WaitCount == 0 || db.Stats().InUse != 0 {
		t.Fatal(db.Stats())
	}
	if !strings.Contains(call("GET", "/metrics", false).Body.String(), "payment_errors_total 2\n") {
		t.Fatal("counter mismatch")
	}
}

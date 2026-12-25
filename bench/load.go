// Load generator for gkbroker. Each connection repeats the life of a task over HTTP/1.1
// keep-alive: enqueue, claim, submit the result, read it back. Prints one JSON line.
//
//	go run load.go -addr 127.0.0.1:8000 -conns 64 -dur 4s
//	go run load.go -addr 127.0.0.1:8000 -fill 100000
package main

import (
	"bufio"
	"encoding/json"
	"flag"
	"fmt"
	"io"
	"log"
	"net"
	"net/http"
	"slices"
	"strings"
	"sync"
	"time"
)

const task = `{"function":"parse","data":["https://example.com/feed/%d",{"retries":3,"tags":["a","b"]}]}`

type conn struct {
	c    net.Conn
	r    *bufio.Reader
	took []time.Duration
}

func (c *conn) do(method, path, body string) []byte {
	start := time.Now()
	fmt.Fprintf(c.c, "%s %s HTTP/1.1\r\nHost: bench\r\nContent-Type: application/json\r\nContent-Length: %d\r\n\r\n%s",
		method, path, len(body), body)
	res, err := http.ReadResponse(c.r, nil)
	if err != nil {
		log.Fatalf("%s %s: %v", method, path, err)
	}
	out, err := io.ReadAll(res.Body)
	res.Body.Close()
	if err != nil || res.StatusCode != 200 {
		log.Fatalf("%s %s: %d %s %v", method, path, res.StatusCode, out, err)
	}
	c.took = append(c.took, time.Since(start))
	return out
}

func dial(addr string) *conn {
	c, err := net.Dial("tcp", addr)
	if err != nil {
		log.Fatal(err)
	}
	return &conn{c: c, r: bufio.NewReader(c)}
}

func main() {
	addr := flag.String("addr", "127.0.0.1:8000", "server address")
	conns := flag.Int("conns", 64, "connections")
	dur := flag.Duration("dur", 4*time.Second, "how long to run")
	fill := flag.Int("fill", 0, "only enqueue this many tasks, in batches of 100")
	flag.Parse()

	if *fill > 0 {
		c := dial(*addr)
		for i := 0; i < *fill; i += 100 {
			items := make([]string, 100)
			for j := range items {
				items[j] = fmt.Sprintf(task, i+j)
			}
			c.do("POST", "/enqueue/batch", `{"tasks":[`+strings.Join(items, ",")+`]}`)
		}
		return
	}

	all := make([]*conn, *conns)
	for i := range all {
		all[i] = dial(*addr)
	}
	start := time.Now()
	var wg sync.WaitGroup
	for i, c := range all {
		wg.Add(1)
		go func() {
			defer wg.Done()
			for n := i; time.Since(start) < *dur; n++ {
				c.do("POST", "/enqueue", fmt.Sprintf(task, n))
				var got struct {
					ID string `json:"task_id"`
				}
				// Another connection may claim this one's task, but every claim follows an
				// enqueue, so one is always waiting.
				if err := json.Unmarshal(c.do("POST", "/tasks/claim?function=parse", ""), &got); err != nil || got.ID == "" {
					log.Fatalf("claimed nothing: %v", err)
				}
				c.do("POST", "/submit_result", `{"task_id":"`+got.ID+`","result":{"ok":true,"items":[1,2,3]}}`)
				c.do("GET", "/result/"+got.ID, "")
			}
		}()
	}
	wg.Wait()
	elapsed := time.Since(start).Seconds()
	var took []time.Duration
	for _, c := range all {
		took = append(took, c.took...)
	}
	slices.Sort(took)
	ms := func(q float64) float64 { return float64(took[int(q*float64(len(took)-1))].Microseconds()) / 1000 }
	fmt.Printf(`{"requests":%d,"rps":%.0f,"p50_ms":%.3f,"p99_ms":%.3f}`+"\n",
		len(took), float64(len(took))/elapsed, ms(0.5), ms(0.99))
}

// A trusted sample HTTP workload compiled from a pinned Git tree.
package main

import (
    "encoding/json"
    "net/http"
    "os"
    "strconv"
)

var version = "initial"

func main() {
    port := os.Getenv("PORT")
    if port == "" { port = "8080" }
    release, _ := strconv.Atoi(os.Getenv("RELEASE"))
    http.HandleFunc("/", func(w http.ResponseWriter, req *http.Request) {
        w.Header().Set("Content-Type", "application/json")
        json.NewEncoder(w).Encode(map[string]any{
            "release": release, "settings": os.Getenv("SETTINGS"),
            "digest": os.Getenv("DIGEST"), "version": version,
            "revision": os.Getenv("REVISION"), "replica": os.Getenv("REPLICA"),
        })
    })
    if http.ListenAndServe(":"+port,nil)!=nil { os.Exit(1) }
}

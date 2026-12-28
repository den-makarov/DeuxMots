// Command fake-google runs a made-up sign-in provider on this computer for local development.
package main

import (
	"flag"
	"fmt"
	"log"
	"net/http"

	"github.com/den-makarov/DeuxMots/server/fakegoogle"
)

func main() {
	port := flag.Int("port", 8099, "port on this computer")
	flag.Parse()
	address := fmt.Sprintf("127.0.0.1:%d", *port)
	provider, err := fakegoogle.New("http://"+address,
		fakegoogle.Person{Subject: "1001", Email: "invited@example.org", Name: "Invited Learner", Verified: true},
		fakegoogle.Person{Subject: "1002", Email: "stranger@example.org", Name: "Uninvited Person", Verified: true},
		fakegoogle.Person{Subject: "1003", Email: "invited@example.org", Name: "Unverified Copy", Verified: false})
	if err != nil {
		log.Fatal(err)
	}
	log.Printf("Fake Google for local testing on http://%s", address)
	log.Fatal(http.ListenAndServe(address, provider))
}

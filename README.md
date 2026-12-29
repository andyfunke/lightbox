# lightbox

A control nexus for a build rail. Every node is represented by one emission. A node only emits;
it never addresses another node. The box holds the wiring, runs each emission's computed checks
(the charge), makes the handshake itself, writes the receipt and opens the next call.

- **Slice and charge.** An emission's payload is the slice. The box computes a true/false charge
  from checks that are independent of the slice (the ticket, the rules, the frozen tests, the host's own runs).
  True transmits the slice. False goes to healing (two fixed loops) or ends the run. A worker's own charge is ignored.
- **Calls.** Every opened ticket is a call: ringing, connected or dropped. At the end no call stays open.
- **Terminal failures.** A run ends in a delivery or in exactly one terminal record naming the node.
- **Restart.** The knot is a chain of receipts; a restart keeps every accepted slice and reopens only what was ringing.
- **No model in any wire.** A model may fill a node. The carrier (`runner.run(box, carrier, host)`) is one swappable function.
- **Grid.** A light's grid position is an arbitrary address. Shuffling positions changes nothing.

Run the tests: `python -m pytest tests -q`.

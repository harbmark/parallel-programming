# Why blocking Send then Recv can deadlock, and why MPI_Sendrecv does not

In the halo exchange every rank must send its boundary rows (N+1 doubles each)
to its neighbours and receive theirs. Suppose every rank first calls blocking
MPI_Send for its top row (to the upper neighbour) and its bottom row (to the
lower neighbour), and only afterwards calls MPI_Recv for the two ghost rows.

MPI may complete a blocking send in two ways. For a small message it copies the
data into an internal buffer (the "eager" protocol) and MPI_Send returns at
once, before the receiver has done anything. Every rank then reaches its
MPI_Recv, the messages are delivered, and the program works. For a large
message the buffer is too small, so MPI uses the "rendezvous" protocol:
MPI_Send does not return until the matching receive has been posted. Now take
two neighbouring ranks i and i+1. Rank i is stuck in MPI_Send to rank i+1,
waiting for i+1 to post a receive, and rank i+1 is stuck in its own MPI_Send to
rank i, waiting for i to post a receive. Neither ever reaches its MPI_Recv, so
neither can continue: a circular wait, and the program hangs. This is why the
same code can run for a small N and hang for a large N: a row of N+1 doubles
crosses the eager limit at some N.

(If every rank only sends upward first, the top rank sends to MPI_PROC_NULL,
which completes immediately, so the blocked sends unwind one rank at a time.
That does not hang, but it serialises the exchange across ranks, which is slow.)

MPI_Sendrecv posts the send and the receive together as one operation, and MPI
may progress both at the same time. A rank can therefore receive from one
neighbour while its send to the other is still waiting, so no circular wait can
form. Using MPI_PROC_NULL for the missing neighbour at the two ends makes that
side of the call do nothing, so all ranks run the same code.

Example, N = 8, P = 3: rank 1 calls Sendrecv with (send row 4 to rank 0,
receive row 6 from rank 2). Rank 0 and rank 2 make matching calls, so every
send meets a receive.

# Why blocking Send then Recv can deadlock, and why MPI_Sendrecv does not

In the halo exchange every rank must send one boundary row to each neighbour
and receive one from each neighbour. Suppose every rank calls blocking
MPI_Send first and MPI_Recv afterwards. For a small message, MPI copies the
data into an internal buffer and MPI_Send returns immediately, so every rank
reaches its MPI_Recv and the program works. A row has N+1 doubles, so as N
grows the message eventually becomes too large for that buffer. Then MPI_Send
cannot return until the matching receive has been posted. Two neighbouring
ranks i and i+1 are then both inside MPI_Send to each other: each waits for
the other to post a receive, but neither can reach its MPI_Recv until its own
send returns. Nobody can continue, so the program hangs (it does not crash).
This is why the same code can work for small N and hang for large N.

MPI_Sendrecv posts the send and the receive together as one operation, so a
rank can receive from one neighbour while its send is still waiting. No
circular wait can form. At the two ends, MPI_PROC_NULL makes that side of the
call do nothing, so all ranks run the same code.

Example, N = 8, P = 3: rank 1 calls Sendrecv with (send row 4 to rank 0,
receive row 6 from rank 2). Rank 0 and rank 2 make matching calls, so every
send meets a receive.

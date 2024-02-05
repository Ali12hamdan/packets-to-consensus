# Project history

Ali Hamdan developed these six Python systems as separate projects. This
repository brings them together with revised implementations, tests and a
shared set of run instructions.

The Git history is a retrospective reconstruction. The author and committer
dates were deliberately arranged between February and June 2024 to group
related changes. They do not establish when the software was written, tested
or published. The dependency lock reflects the environment used for the
consolidation. [GitHub Actions](https://github.com/Ali12hamdan/packets-to-consensus/actions)
and [release records](https://github.com/Ali12hamdan/packets-to-consensus/releases)
show the actual verification and publication dates.

## Scope of the source

The UDP packet format, TCP list format, ZeroMQ topics and RPC interfaces
remain compatible with the earlier clients. The revised clients, local
process launcher and test fixtures run independently of the original
project archives. The counter preserves the original Raft service contract.
The earlier node implementation credited
[simple-raft](https://github.com/chapin666/simple-raft) as a reference.

Example data, service addresses and temporary storage are local to the
demonstrations. The original task descriptions, feedback and supplied
client programs are outside the repository.

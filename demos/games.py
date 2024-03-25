"""Race eight opening moves per board and finish one game over real gRPC."""

import threading
from concurrent.futures import ThreadPoolExecutor

import grpc
import tic_tac_toe_pb2 as pb
import tic_tac_toe_pb2_grpc as rpc

from demos.support import endpoint, execute
from tic_tac_toe.server import MARKS, TicTacToeServicer


def match(stub):
    games = [stub.CreateGame(pb.CreateGameRequest(), timeout=4).id for _ in range(16)]
    gate = threading.Barrier(16, timeout=8)

    def move(game, mark, cell):
        return stub.MakeMove(
            pb.MakeMoveRequest(game_id=game, move=pb.Move(mark=mark, cell=cell)), timeout=4
        )

    def compete(game):
        gate.wait()
        try:
            move(game, pb.MARK_CROSS, 5)
            return "OK"
        except grpc.RpcError as error:
            if error.code() != grpc.StatusCode.FAILED_PRECONDITION:
                raise
            return error.code().name

    # Release two boards together. Report in request order, independent of
    # completion order. There is no promise about which request will succeed.
    boards = []
    with ThreadPoolExecutor(16) as pool:
        for i in range(0, len(games), 2):
            pair = games[i : i + 2]
            results = list(pool.map(compete, [g for g in pair for _ in range(8)]))
            for j, game in enumerate(pair):
                statuses = results[8 * j : 8 * (j + 1)]
                state = stub.GetGame(pb.GetGameRequest(game_id=game), timeout=4)
                if (
                    statuses.count("OK") != 1
                    or len(state.moves) != 1
                    or state.moves[0].cell != 5
                    or state.turn != pb.MARK_NOUGHT
                ):
                    raise RuntimeError(f"Invalid opening on board {game}")
                boards.append(dict(game=game, requests=statuses))
    print("128 competing openings across 16 boards. 16 accepted, 112 rejected.")
    for mark, cell in [
        (pb.MARK_NOUGHT, 1),
        (pb.MARK_CROSS, 3),
        (pb.MARK_NOUGHT, 2),
        (pb.MARK_CROSS, 7),
    ]:
        last = move(games[0], mark, cell)
    if not last.is_finished or not last.HasField("winner") or last.winner != pb.MARK_CROSS:
        raise RuntimeError("The continuation did not end in a diagonal win")
    moves = [dict(mark=MARKS[m.mark], cell=m.cell) for m in last.moves]
    print(f"Board {games[0]} ends with {MARKS[last.winner]} winning on cells 3, 5 and 7.")
    return dict(boards=boards, moves=moves, winner=MARKS[last.winner])


def run():
    with endpoint() as (server, address):
        rpc.add_TicTacToeServicer_to_server(TicTacToeServicer(), server)
        server.start()
        with grpc.insecure_channel(address) as channel:
            return match(rpc.TicTacToeStub(channel))


if __name__ == "__main__":
    execute(run, __doc__)

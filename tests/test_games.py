import re
from concurrent.futures import ThreadPoolExecutor

import grpc
import pytest
import tic_tac_toe_pb2 as ttt
import tic_tac_toe_pb2_grpc as rpc

from tic_tac_toe.server import LINES, TicTacToeServicer

X, NOUGHT = ttt.MARK_CROSS, ttt.MARK_NOUGHT


@pytest.fixture
def games(launch):
    logs = launch("tic_tac_toe/server.py", 0, "--host", "127.0.0.1", ready="Server listening")
    port = re.search(r":(\d+)\.\.\.", logs())[1]
    with grpc.insecure_channel(f"127.0.0.1:{port}") as channel:
        grpc.channel_ready_future(channel).result(timeout=4)
        yield rpc.TicTacToeStub(channel), logs


def move(stub, game_id, cell, mark):
    request = ttt.MakeMoveRequest(game_id=game_id, move=ttt.Move(cell=cell, mark=mark))
    return stub.MakeMove(request, timeout=4)


def test_all_lines_and_both_marks():
    for line in LINES:
        for mark in X, NOUGHT:
            moves = [ttt.Move(cell=c, mark=mark) for c in line]
            assert TicTacToeServicer.get_winner(moves) == mark


@pytest.mark.integration
@pytest.mark.parametrize(
    ("cells", "winner"),
    [([5, 1, 3, 2, 7], X), ([1, 2, 3, 5, 4, 8], NOUGHT), ([1, 2, 3, 5, 4, 6, 8, 7, 9], None)],
)
def test_finished_game_fields(games, cells, winner):
    stub, _ = games
    game = stub.CreateGame(ttt.CreateGameRequest(), timeout=3)
    for cell in cells:
        assert game.HasField("turn") and not game.HasField("winner")
        game = move(stub, game.id, cell, game.turn)
    assert game.is_finished and not game.HasField("turn")
    assert game.HasField("winner") == (winner is not None)
    if winner is not None:
        assert game.winner == winner
    with pytest.raises(grpc.RpcError) as exc:
        move(stub, game.id, 9, X)
    assert exc.value.code() == grpc.StatusCode.FAILED_PRECONDITION


@pytest.mark.integration
def test_invalid_requests_are_logged(games):
    stub, logs = games
    g = stub.CreateGame(ttt.CreateGameRequest(), timeout=3)
    with pytest.raises(grpc.RpcError) as exc:
        stub.GetGame(ttt.GetGameRequest(game_id=73), timeout=3)
    assert exc.value.code() == grpc.StatusCode.NOT_FOUND
    for game_id, cell, mark, code in [
        (72, 1, X, grpc.StatusCode.NOT_FOUND),
        (g.id, 0, X, grpc.StatusCode.INVALID_ARGUMENT),
        (g.id, 10, X, grpc.StatusCode.INVALID_ARGUMENT),
        (g.id, 3, 12, grpc.StatusCode.INVALID_ARGUMENT),
        (g.id, 1, NOUGHT, grpc.StatusCode.FAILED_PRECONDITION),
    ]:
        with pytest.raises(grpc.RpcError) as exc:
            move(stub, game_id, cell, mark)
        assert exc.value.code() == code
    move(stub, g.id, 1, X)
    with pytest.raises(grpc.RpcError) as exc:
        move(stub, g.id, 1, NOUGHT)
    assert exc.value.code() == grpc.StatusCode.FAILED_PRECONDITION
    assert "GetGame(game_id=73)" in logs()
    assert logs().count("MakeMove(") == 7


@pytest.mark.integration
def test_concurrent_games_and_competing_moves(games):
    stub, _ = games

    def compete(game_id):
        try:
            move(stub, game_id, 5, X)
            return True
        except grpc.RpcError as exc:
            assert exc.code() == grpc.StatusCode.FAILED_PRECONDITION
            return False

    with ThreadPoolExecutor(max_workers=16) as pool:
        ids = list(
            pool.map(
                lambda _: stub.CreateGame(ttt.CreateGameRequest(), timeout=4).id, range(16)
            )
        )
        assert len(set(ids)) == 16
        results = list(pool.map(compete, [g for g in ids for _ in range(8)]))
    assert sum(results) == 16
    for game_id in ids:
        game = stub.GetGame(ttt.GetGameRequest(game_id=game_id), timeout=3)
        assert len(game.moves) == 1 and game.turn == NOUGHT

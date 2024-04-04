"""Play as X or O. Share the game ID with a second terminal."""

import argparse
import time

import grpc
import tic_tac_toe_pb2 as ttt
import tic_tac_toe_pb2_grpc as ttt_grpc

MARKS = {"X": ttt.MARK_CROSS, "O": ttt.MARK_NOUGHT}


def draw(game):
    cells = [str(i) for i in range(1, 10)]
    for move in game.moves:
        cells[move.cell - 1] = "X" if move.mark == ttt.MARK_CROSS else "O"
    print("\n---------\n".join(" | ".join(cells[i : i + 3]) for i in range(0, 9, 3)))


def play(stub, symbol, game_id):
    mark = MARKS[symbol]
    if game_id is None:
        game = stub.CreateGame(ttt.CreateGameRequest(), timeout=3)
    else:
        game = stub.GetGame(ttt.GetGameRequest(game_id=game_id), timeout=3)
    print(f"Game {game.id} · playing {symbol}")
    while not game.is_finished:
        draw(game)
        if game.turn != mark:
            print("Waiting for the other player...")
            while not game.is_finished and game.turn != mark:
                time.sleep(0.5)
                game = stub.GetGame(ttt.GetGameRequest(game_id=game.id), timeout=3)
            continue
        choice = input("Cell [1–9]: ").strip()
        if choice not in {str(n) for n in range(1, 10)}:
            continue
        move = ttt.Move(mark=mark, cell=int(choice))
        try:
            game = stub.MakeMove(ttt.MakeMoveRequest(game_id=game.id, move=move), timeout=3)
        except grpc.RpcError as exc:
            if exc.code() != grpc.StatusCode.FAILED_PRECONDITION:
                raise
            print(exc.details())
            game = stub.GetGame(ttt.GetGameRequest(game_id=game.id), timeout=3)
    draw(game)
    if not game.HasField("winner"):
        print("Draw.")
    else:
        print("You won!" if game.winner == mark else "You lost.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("server")
    parser.add_argument("symbol", choices=MARKS)
    parser.add_argument("--game", type=int)
    args = parser.parse_args()
    try:
        with grpc.insecure_channel(args.server) as channel:
            play(ttt_grpc.TicTacToeStub(channel), args.symbol, args.game)
    except (KeyboardInterrupt, EOFError):
        print("Exiting...")
    except grpc.RpcError as error:
        parser.exit(1, f"{error.code().name}: {error.details()}\n")

"""Concurrent games with one atomic transition per accepted move."""

import argparse
import threading
from concurrent import futures
from dataclasses import dataclass, field

import grpc
import tic_tac_toe_pb2 as ttt
import tic_tac_toe_pb2_grpc as ttt_grpc

MARKS = {ttt.MARK_CROSS: "X", ttt.MARK_NOUGHT: "O"}
LINES = (
    (1, 2, 3),
    (4, 5, 6),
    (7, 8, 9),
    (1, 4, 7),
    (2, 5, 8),
    (3, 6, 9),
    (1, 5, 9),
    (3, 5, 7),
)


@dataclass
class Match:
    game: ttt.Game
    lock: threading.Lock = field(default_factory=threading.Lock)


class TicTacToeServicer(ttt_grpc.TicTacToeServicer):
    def __init__(self):
        self.games: dict[int, Match] = {}
        self.registry = threading.Lock()
        self.last_id = 0

    @staticmethod
    def get_winner(moves):
        board = {move.cell: move.mark for move in moves}
        for a, b, c in LINES:
            if a in board and board[a] == board.get(b) == board.get(c):
                return board[a]
        return None

    def _lookup(self, game_id, context):
        with self.registry:
            match = self.games.get(game_id)
        if match is None:
            context.abort(grpc.StatusCode.NOT_FOUND, f"Game {game_id} not found.")
        return match

    def CreateGame(self, request, context):
        print("CreateGame()")
        with self.registry:
            self.last_id += 1
            game = ttt.Game(id=self.last_id, turn=ttt.MARK_CROSS)
            self.games[game.id] = Match(game)
        return game

    def GetGame(self, request, context):
        print(f"GetGame(game_id={request.game_id})")
        match = self._lookup(request.game_id, context)
        with match.lock:
            return match.game

    def MakeMove(self, request, context):
        move = request.move
        mark = MARKS.get(move.mark, str(move.mark))
        print(f"MakeMove(game_id={request.game_id}, move=Move(mark={mark}, cell={move.cell}))")
        match = self._lookup(request.game_id, context)
        with match.lock:
            if not 1 <= move.cell <= 9 or move.mark not in MARKS:
                context.abort(
                    grpc.StatusCode.INVALID_ARGUMENT, "Use X or O and a cell from 1 to 9."
                )
            if match.game.is_finished:
                context.abort(grpc.StatusCode.FAILED_PRECONDITION, "Game is already finished.")
            if move.mark != match.game.turn:
                context.abort(grpc.StatusCode.FAILED_PRECONDITION, "It is not your turn.")
            if any(m.cell == move.cell for m in match.game.moves):
                context.abort(grpc.StatusCode.FAILED_PRECONDITION, "Cell is already occupied.")

            # gRPC may serialize a previous response after the lock is released.
            # Publish a new snapshot so the earlier one never changes.
            game = ttt.Game()
            game.CopyFrom(match.game)
            game.moves.append(move)
            winner = self.get_winner(game.moves)
            if winner is not None or len(game.moves) == 9:
                game.is_finished = True
                game.ClearField("turn")
                if winner is not None:
                    game.winner = winner
            else:
                game.turn = ttt.MARK_CROSS if move.mark == ttt.MARK_NOUGHT else ttt.MARK_NOUGHT
            match.game = game
            return game


def serve(host: str, port: int):
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=10))
    ttt_grpc.add_TicTacToeServicer_to_server(TicTacToeServicer(), server)
    bound = server.add_insecure_port(f"{host}:{port}")
    server.start()
    print(f"Server listening on {host}:{bound}...", flush=True)
    try:
        server.wait_for_termination()
    except KeyboardInterrupt:
        print("Exiting...")
    finally:
        server.stop(1).wait()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("port", type=int)
    parser.add_argument("--host", default="0.0.0.0")
    args = parser.parse_args()
    serve(args.host, args.port)

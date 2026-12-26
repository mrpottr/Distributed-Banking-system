"""HTTP adapter for the React client; it calls the existing BankingService gRPC API."""
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import grpc

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from proto import banking_pb2, banking_pb2_grpc


class Gateway(BaseHTTPRequestHandler):
    channel = grpc.insecure_channel("127.0.0.1:50051")
    banking = banking_pb2_grpc.BankingServiceStub(channel)

    def log_message(self, format, *args):
        print("Gateway: " + format % args)

    def send_json(self, status, payload):
        raw = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
        self.end_headers()

    def do_POST(self):
        try:
            size = int(self.headers.get("Content-Length", "0"))
            data = json.loads(self.rfile.read(size) or b"{}")
            route = self.path.rstrip("/").split("/")[-1]
            result = self.dispatch(route, data)
            self.send_json(200, result)
        except ValueError as error:
            self.send_json(400, {"message": str(error), "code": "rejected"})
        except grpc.RpcError:
            self.send_json(503, {"message": "The banking service is unavailable.", "code": "unavailable"})
        except Exception:
            self.send_json(500, {"message": "Something went wrong. Try again.", "code": "rejected"})

    def token(self):
        value = self.headers.get("Authorization", "")
        return value[7:] if value.startswith("Bearer ") else ""

    @staticmethod
    def amount(data):
        value = data.get("amount")
        if not isinstance(value, (int, float)) or isinstance(value, bool) or value <= 0:
            raise ValueError("Enter an amount above $0.")
        return float(value)

    def transaction(self, response):
        if not response.success:
            raise ValueError("The transaction could not be completed. Check your balance and try again.")
        return {"balance": response.balance, "fee": response.fee, "transferId": response.transfer_id}

    def dispatch(self, route, data):
        if route == "login":
            response = self.banking.Login(banking_pb2.LoginRequest(
                username=str(data.get("username", "")), password=str(data.get("password", ""))))
            if not response.success:
                raise ValueError(response.message or "Incorrect username or password.")
            return {"token": response.token, "username": str(data.get("username", ""))}
        if route == "register":
            response = self.banking.CreateAccount(banking_pb2.CreateAccountRequest(
                username=str(data.get("username", "")), password=str(data.get("password", "")),
                initial_balance=float(data.get("initial_balance", 0))))
            if not response.success:
                raise ValueError(response.message or "Account creation failed.")
            return {"message": response.message}
        if route == "balance":
            response = self.banking.GetBalance(banking_pb2.BalanceRequest(token=self.token()))
            return {"balance": response.balance}
        if route == "deposit":
            return self.transaction(self.banking.Deposit(banking_pb2.DepositRequest(token=self.token(), amount=self.amount(data))))
        if route == "withdraw":
            return self.transaction(self.banking.Withdraw(banking_pb2.WithdrawRequest(token=self.token(), amount=self.amount(data))))
        if route == "transfer":
            return self.transaction(self.banking.Transfer(banking_pb2.TransferRequestInternal(
                token=self.token(), receiver=str(data.get("receiver", "")), amount=self.amount(data))))
        if route == "transfer-status":
            response = self.banking.GetTransferStatus(banking_pb2.TransferStatusRequest(
                transfer_id=str(data.get("transfer_id", ""))))
            return {"status": response.status}
        if route == "logout":
            # The original service has no logout RPC. The client discards its token here.
            return {}
        raise ValueError("Unknown API endpoint.")


if __name__ == "__main__":
    print("Trivault API gateway running at http://127.0.0.1:8080")
    ThreadingHTTPServer(("127.0.0.1", 8080), Gateway).serve_forever()

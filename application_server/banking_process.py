import grpc
from concurrent import futures
import json
import sqlite3
import sys
import os
import secrets
import time
import base64
import hashlib
import hmac
import math
#imports necessary libraries and modules to run the progrogram including libraries to enable session timeout tokens
project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

from proto import banking_pb2, banking_pb2_grpc, database_pb2, database_pb2_grpc
from application_server.fee_calculator import calculate_fee


PASSWORD_SCHEME = "scrypt"


def verify_password(password, stored_password):
    """Verify a password against the salted scrypt record held by the database."""
    try:
        scheme, n, r, p, salt, expected = stored_password.split("$")
        if scheme != PASSWORD_SCHEME:
            return False
        decode = lambda value: base64.urlsafe_b64decode(value.encode("ascii"))
        actual = hashlib.scrypt(
            password.encode("utf-8"), salt=decode(salt), n=int(n), r=int(r), p=int(p)
        )
        return hmac.compare_digest(actual, decode(expected))
    except (AttributeError, ValueError, TypeError):
        return False


def is_valid_amount(amount):
    return math.isfinite(amount) and amount > 0

class BankingService(banking_pb2_grpc.BankingServiceServicer):
    """
    This class handles the core business logic for our banking system. It acts as a middleman between the client and the database server,
    ensuring that all operations like logins, deposits, and transfers are processed securely and correctly.
    """
    def __init__(self):
        """
        When the banking service starts up, we need to establish a connection with the database server. This allows us to talk to the tier-3 
        storage layer where all the actual account data lives.
        """
        print("Connecting to Database Server on localhost:50052...")
        self.db_channel = grpc.insecure_channel('127.0.0.1:50052')
        self.db_stub = database_pb2_grpc.DatabaseServiceStub(self.db_channel)
        
        self.tokens = {}
        self.SESSION_TIMEOUT = 600 #set timer to 10 minutes for session tokens

    def Login(self, request, context):
        """
        It checks the provided username and password against the database once user trying to log in. If they match, it generates a unique security token that the user
        can use for future requests, keeping their session active for 10 minutes.
        """
        try:
            response = self.db_stub.GetAccount(database_pb2.GetAccountRequest(username=request.username))
            
            if response.found:
                db_password = response.password
                
                if db_password and verify_password(request.password, db_password):
                    token = secrets.token_urlsafe(32)
                    expiry = time.time() + self.SESSION_TIMEOUT
                    self.tokens[token] = (request.username, expiry)
                    return banking_pb2.LoginResponse(token=token, success=True, message="Login successful")
                return banking_pb2.LoginResponse(token="", success=False, message="Invalid username or password")
            
            return banking_pb2.LoginResponse(token="", success=False, message="Invalid username or password")
            
        except grpc.RpcError as e:
            return banking_pb2.LoginResponse(token="", success=False, message="Service unavailable")

    def validate_token(self, token):
        """
        This is a helper function that used to ensure a user is still logged in. It checks if the security token provided by the client is valid and hasn't
        expired yet. If it's valid, it refreshes the timer so the user doesn't get logged out while they are actively using the app.
        """
        if token in self.tokens:
            username, expiry = self.tokens[token]
            if time.time() < expiry: #check if session is still valid
                self.tokens[token] = (username, time.time() + self.SESSION_TIMEOUT)
                return username
            else:
                del self.tokens[token]  #logout user if session expires
                print(f"Session expired for {username}")
        return None

    def Deposit(self, request, context):
        """
        The Deposit function allows users to add money to their account. First, it verifies their session. Then, it calculate any applicable fees,
        deduct them from the deposit amount, and update the final balance in the database server.
        """
        username = self.validate_token(request.token)
        if username:
            try:
                acc_resp = self.db_stub.GetAccount(database_pb2.GetAccountRequest(username=username))
                if not acc_resp.found:
                    return banking_pb2.TransactionResponse(success=False, balance=0)
                if not is_valid_amount(request.amount):
                    return banking_pb2.TransactionResponse(success=False, balance=acc_resp.balance)
                
                fee = calculate_fee(request.amount) #calculates transfer fee
                net_amount = request.amount - fee
                
                if net_amount < 0:  #check if deposit amount is valid
                     return banking_pb2.TransactionResponse(success=False, balance=acc_resp.balance)

                new_balance = acc_resp.balance + net_amount  #calculate new balance
                update_resp = self.db_stub.UpdateBalance(database_pb2.UpdateBalanceRequest(
                    username=username, new_balance=new_balance
                ))
                
                if update_resp.success:
                    return banking_pb2.TransactionResponse(success=True, balance=new_balance, fee=fee)
            except grpc.RpcError:
                pass
        return banking_pb2.TransactionResponse(success=False, balance=0)

    def Withdraw(self, request, context):
        """
        The Withdraw function handles taking money out of an account. It checks if the user is logged in and if they have enough money to
        cover both the withdrawal amount and the processing fee. If everything looks good, it updates the balance accordingly.
        """
        username = self.validate_token(request.token)
        if username:
            try:
                acc_resp = self.db_stub.GetAccount(database_pb2.GetAccountRequest(username=username))
                if not acc_resp.found:
                    return banking_pb2.TransactionResponse(success=False, balance=0)
                if not is_valid_amount(request.amount):
                    return banking_pb2.TransactionResponse(success=False, balance=acc_resp.balance)
                
                fee = calculate_fee(request.amount) #calculate withdrawal fee
                total_deduction = request.amount + fee
                
                if acc_resp.balance >= total_deduction: #check if withdrawal amount is valid
                    new_balance = acc_resp.balance - total_deduction #calculate new balance
                    update_resp = self.db_stub.UpdateBalance(database_pb2.UpdateBalanceRequest(
                        username=username, new_balance=new_balance
                    ))
                    
                    if update_resp.success:
                        return banking_pb2.TransactionResponse(success=True, balance=new_balance, fee=fee)
            except grpc.RpcError:
                pass
        return banking_pb2.TransactionResponse(success=False, balance=0)

    def GetBalance(self, request, context):
        """
        This function simply retrieves the current balance for a logged-in user. It's a quick way for users to see how much money they have in 
        their account without performing any other transactions.
        """
        username = self.validate_token(request.token)
        if username:
            try:  #try to get account balance
                acc_resp = self.db_stub.GetAccount(database_pb2.GetAccountRequest(username=username))
                if acc_resp.found:
                    return banking_pb2.BalanceResponse(balance=acc_resp.balance)
            except grpc.RpcError:  #catch any RPC errors
                pass
        return banking_pb2.BalanceResponse(balance=0)

    def Transfer(self, request, context):
        """
        The Transfer function manages moving money from one user's account to another. It verifies the sender's identity, ensures they have enough funds (including fees),
        checks that the receiver actually exists, and then updates both balances. Finally, it records a permanent receipt of this transaction for tracking purposes.
        """
        sender = self.validate_token(request.token)
        if not sender:
            return banking_pb2.TransactionResponse(success=False, balance=0)
        if not is_valid_amount(request.amount):
            return banking_pb2.TransactionResponse(success=False, balance=0)
        
        fee = calculate_fee(request.amount) #calculate transfer fee
        total_deduction = request.amount + fee

        try:
            sender_resp = self.db_stub.GetAccount(database_pb2.GetAccountRequest(username=sender))
            if not sender_resp.found:
                return banking_pb2.TransactionResponse(success=False, balance=0)
            
            if sender_resp.balance < total_deduction: #check if sender has enough funds
                return banking_pb2.TransactionResponse(success=False, balance=sender_resp.balance)
            
            if sender == request.receiver: #check if user is trying to transfer money to himself/herself
                return banking_pb2.TransactionResponse(success=False, balance=sender_resp.balance)

            receiver_resp = self.db_stub.GetAccount(database_pb2.GetAccountRequest(username=request.receiver))
            if not receiver_resp.found: #check if receiver exists
                return banking_pb2.TransactionResponse(success=False, balance=sender_resp.balance)
            
            new_sender_balance = sender_resp.balance - total_deduction #calculate new sender balance
            new_receiver_balance = receiver_resp.balance + request.amount #calculate new receiver balance
            
            self.db_stub.UpdateBalance(database_pb2.UpdateBalanceRequest(
                username=sender, new_balance=new_sender_balance)) #update sender balance
                
            self.db_stub.UpdateBalance(database_pb2.UpdateBalanceRequest(
                username=request.receiver, new_balance=new_receiver_balance)) #update receiver balance

            import uuid
            import datetime
            transfer_id = str(uuid.uuid4())
            timestamp = datetime.datetime.now().isoformat()
            
            self.db_stub.RecordTransfer(database_pb2.RecordTransferRequest( #record transfer information
                transfer_id=transfer_id,
                sender=sender,
                receiver=request.receiver,
                amount=request.amount,
                status="COMPLETED",
                timestamp=timestamp
            ))

            return banking_pb2.TransactionResponse(success=True, balance=new_sender_balance, transfer_id=transfer_id, fee=fee)
            
        except grpc.RpcError:
             return banking_pb2.TransactionResponse(success=False, balance=0)
    
    def CreateAccount(self, request, context):
        """
        The CreateAccount function allows new users to join the bank. It takes a username, password, and an optional starting balance, then 
        asks the database server to store this new information securely.
        """
        if not request.username:
            return banking_pb2.CreateAccountResponse(success=False, message="Username cannot be empty.")
        #get initial balance and password
        try:
            initial_balance = getattr(request, 'initial_balance', 0.0)
            password = getattr(request, 'password', "").strip()

            if len(password) < 12:
                return banking_pb2.CreateAccountResponse(success=False, message="Password must be at least 12 characters long.")
            if not math.isfinite(initial_balance) or initial_balance < 0:
                return banking_pb2.CreateAccountResponse(success=False, message="Initial balance must be a finite amount of zero or more.")

            create_resp = self.db_stub.CreateAccount(database_pb2.CreateAccountRequest( #create account
                username=request.username,
                password=password,
                balance=initial_balance
            ))
            
            if create_resp.success: #check if account was created successfully
                return banking_pb2.CreateAccountResponse(success=True, message="Account created successfully.")
            else:
                 return banking_pb2.CreateAccountResponse(success=False, message=create_resp.message)
                 
        except grpc.RpcError as e:
            return banking_pb2.CreateAccountResponse(success=False, message=f"Database error: {e}")
    
    def SubmitTransfer(self, request, context):
        """
        SubmitTransfer is another way to trigger a funds movement, similar to Transfer. It's designed to be used when a more detailed response status is needed
        by the client application.
        """
        sender = self.validate_token(request.token)
        if not sender: #check if sender is logged in
            return banking_pb2.TransferResponse(transfer_id="", status="FAILED")
        if not is_valid_amount(request.amount):
            return banking_pb2.TransferResponse(transfer_id="", status="FAILED")
        
        fee = calculate_fee(request.amount)
        total_deduction = request.amount + fee

        try:
            sender_resp = self.db_stub.GetAccount(database_pb2.GetAccountRequest(username=sender))
            if not sender_resp.found or sender_resp.balance < total_deduction:
                 return banking_pb2.TransferResponse(transfer_id="", status="FAILED")
            #check if receiver exists
            if sender == request.recipient_account: #check if user is trying to transfer money to himself/herself
                return banking_pb2.TransferResponse(transfer_id="", status="FAILED")

            receiver_resp = self.db_stub.GetAccount(database_pb2.GetAccountRequest(username=request.recipient_account))
            if not receiver_resp.found:
                 return banking_pb2.TransferResponse(transfer_id="", status="FAILED")
                 
            new_sender_bal = sender_resp.balance - total_deduction
            new_receiver_bal = receiver_resp.balance + request.amount
            #update sender and receiver balances
            self.db_stub.UpdateBalance(database_pb2.UpdateBalanceRequest(username=sender, new_balance=new_sender_bal))
            self.db_stub.UpdateBalance(database_pb2.UpdateBalanceRequest(username=request.recipient_account, new_balance=new_receiver_bal))
            
            import uuid
            import datetime
            transfer_id = str(uuid.uuid4())
            timestamp = datetime.datetime.now().isoformat()

            self.db_stub.RecordTransfer(database_pb2.RecordTransferRequest( #record transfer information
                transfer_id=transfer_id,
                sender=sender,
                receiver=request.recipient_account,
                amount=request.amount,
                status="COMPLETED",
                timestamp=timestamp
            ))
            
            return banking_pb2.TransferResponse(transfer_id=transfer_id, status="COMPLETED")
            
        except grpc.RpcError:
            return banking_pb2.TransferResponse(transfer_id="", status="FAILED")
    
    def GetTransferStatus(self, request, context):
        #This function allows anyone with a transaction ID to check whether a specific transfer was successful or if it's still being processed.
        
        try: #get transfer status
            response = self.db_stub.GetTransferStatus(database_pb2.GetTransferStatusRequest(transfer_id=request.transfer_id))
            if response.found:
                return banking_pb2.TransferStatusResponse(status=response.status)
            else:
                 return banking_pb2.TransferStatusResponse(status="NOT_FOUND")
        except grpc.RpcError:
            return banking_pb2.TransferStatusResponse(status="ERROR")

def serve():
    """
    This is the main entry point for starting the Banking Server. It sets up the gRPC communication portal and waits for clients to connect
    and start performing banking operations.
    """
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=10))
    banking_pb2_grpc.add_BankingServiceServicer_to_server(BankingService(), server)
    server.add_insecure_port('127.0.0.1:50051')
    server.start()
    print("="*70)
    print("Banking Server (Tier 2) is running on localhost:50051")
    print("Press Ctrl+C to stop the server")
    print("="*70)
    try:
        server.wait_for_termination()
    except KeyboardInterrupt:
        print("\nShutting down server...")
        server.stop(0)

if __name__ == '__main__':
    serve()

"""
Student ID: 10696409
Student Name: Minindu Baranasuriya
Unit Id: CSI3344
Unit Name: Distributed Systems
Assignment 2: Banking System with gRPC
Submitted to: Mr. Dammike Mendis
"""

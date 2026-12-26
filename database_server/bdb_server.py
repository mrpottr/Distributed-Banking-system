import grpc
from concurrent import futures
import sqlite3
import threading
import sys
import os
import base64
import hashlib
import math
import secrets

#imports necessary libraries as above to create the bdb server.

project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

from proto import database_pb2, database_pb2_grpc


PASSWORD_SCHEME = "scrypt"
SCRYPT_N = 2 ** 14
SCRYPT_R = 8
SCRYPT_P = 1


def hash_password(password):
    """Return a salted scrypt password record suitable for database storage."""
    salt = secrets.token_bytes(16)
    derived_key = hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P
    )
    encode = lambda value: base64.urlsafe_b64encode(value).decode("ascii")
    return f"{PASSWORD_SCHEME}${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${encode(salt)}${encode(derived_key)}"

class DatabaseService(database_pb2_grpc.DatabaseServiceServicer):
    """
    This class directly interacts with the SQLite database to store and retrieve information about accounts and transactions, 
    ensuring data persists even if servers are restarted.
    """
    def __init__(self):
        """
        When the database service starts, it sets up a connection to the local SQLite file. 
        It also makes sure all the necessary tables exist and are ready to store user accounts and transfer histories.
        """
        db_path = os.path.join(project_root, 'banking.db')
        print(f"Connecting to database at: {db_path}")
        self.db = sqlite3.connect(db_path, check_same_thread=False)
        self.cursor = self.db.cursor()
        self.lock = threading.Lock()
        #create accounts table if it doesn't exist
        self.cursor.execute('''CREATE TABLE IF NOT EXISTS accounts 
                              (username TEXT PRIMARY KEY, password TEXT, balance REAL NOT NULL DEFAULT 0.0)''')
        
        #create transfers table if it doesn't exist
        self.cursor.execute('''CREATE TABLE IF NOT EXISTS transfers 
                              (transfer_id TEXT PRIMARY KEY, sender TEXT, receiver TEXT, amount REAL, status TEXT, timestamp TEXT)''')

        self.cursor.execute("PRAGMA table_info(accounts)") #check if password column exists
        columns = [column[1] for column in self.cursor.fetchall()]
        if 'password' not in columns:
            try:
                self.cursor.execute("ALTER TABLE accounts ADD COLUMN password TEXT")
                self.db.commit()
                print("Added password column to accounts table")
            except sqlite3.OperationalError:
                pass 

        # Upgrade legacy plaintext records before they can be used for login.
        self.cursor.execute("SELECT username, password FROM accounts")
        for username, password in self.cursor.fetchall():
            if password and not str(password).startswith(f"{PASSWORD_SCHEME}$"):
                self.cursor.execute(
                    "UPDATE accounts SET password = ? WHERE username = ?",
                    (hash_password(str(password)), username)
                )
        self.db.commit()

        self.cursor.execute("SELECT COUNT(*) FROM accounts")
        if self.cursor.fetchone()[0] == 0:
            sample_users = [
                ('alice', hash_password('password1'), 5000.0),
                ('bob', hash_password('password2'), 3000.0)
            ]
            self.cursor.executemany('INSERT INTO accounts (username, password, balance) VALUES (?, ?, ?)', sample_users)
            self.db.commit()
            print("Initialized sample users: alice, bob")
    
    def GetAccount(self, request, context):
        """
        This function fetches account details for a specific username. It looks up the user in our database and returns their current 
        balance and security password so the banking server can verify them.
        """
        try:
            with self.lock:
                self.cursor.execute("SELECT username, password, balance FROM accounts WHERE username=?", (request.username,))
                row = self.cursor.fetchone()
            if row:
                username, password, balance = row
                return database_pb2.GetAccountResponse( #get account details
                    username=username,
                    password=str(password) if password else "",
                    balance=balance,
                    found=True
                )
            else:
                return database_pb2.GetAccountResponse(found=False)
        except Exception as e:
            print(f"Error getting account {request.username}: {e}")
            return database_pb2.GetAccountResponse(found=False)

    def UpdateBalance(self, request, context):
        """
        The UpdateBalance function is used to change how much money a user has. This is called whenever a deposit, withdrawal, 
        or transfer is completed successfully.
        """
        try:
            with self.lock:
                self.cursor.execute("UPDATE accounts SET balance = ? WHERE username = ?", 
                                  (request.new_balance, request.username))
                self.db.commit()
                rowcount = self.cursor.rowcount #get number of rows updated
            if rowcount > 0:
                return database_pb2.UpdateBalanceResponse(success=True, message="Balance updated")
            else:
                return database_pb2.UpdateBalanceResponse(success=False, message="User not found")
        except Exception as e:
            print(f"Error updating balance for {request.username}: {e}")
            return database_pb2.UpdateBalanceResponse(success=False, message=str(e))

    def CreateAccount(self, request, context):
#This function handles the permanent storage of a new user's information. It saves their chosen username, password, and starting balance into our database records.

        if not math.isfinite(request.balance) or request.balance < 0:
            return database_pb2.CreateAccountResponse(
                success=False,
                message="Initial balance must be a finite amount of zero or more."
            )

        try:
            with self.lock:
                self.cursor.execute("INSERT INTO accounts (username, password, balance) VALUES (?, ?, ?)", 
                                  (request.username, hash_password(request.password), request.balance))
                self.db.commit()
            return database_pb2.CreateAccountResponse(
                success=True,
                message="Account created successfully."
            )
        except sqlite3.IntegrityError:
            return database_pb2.CreateAccountResponse(
                success=False,
                message="Username already exists."
            )
        except Exception as e:
            print(f"Error creating account {request.username}: {e}")
            return database_pb2.CreateAccountResponse(
                success=False,
                message=f"An error occurred: {str(e)}"
            )

    def CheckAccountExists(self, request, context):
#An utility function to see if a username is already taken or if a intended receiver for a transfer actually has an account with us.
        
        try:
            self.cursor.execute("SELECT 1 FROM accounts WHERE username=?", (request.username,))
            exists = self.cursor.fetchone() is not None
            return database_pb2.CheckAccountExistsResponse(exists=exists)
        except Exception as e:
            print(f"Error checking account {request.username}: {e}")
            return database_pb2.CheckAccountExistsResponse(exists=False)

    def RecordTransfer(self, request, context):
        """
        Whenever money moves between accounts, we use this function to log the details. This creates a permanent audit trail of who sent 
        money, who received it, when, and how much.
        """
        try:
            with self.lock:
                self.cursor.execute("INSERT INTO transfers (transfer_id, sender, receiver, amount, status, timestamp) VALUES (?, ?, ?, ?, ?, ?)", 
                                  (request.transfer_id, request.sender, request.receiver, request.amount, request.status, request.timestamp))
                self.db.commit()
            return database_pb2.RecordTransferResponse(success=True, message="Transfer recorded")
        except Exception as e:
            print(f"Error recording transfer {request.transfer_id}: {e}")
            return database_pb2.RecordTransferResponse(success=False, message=str(e))

    def GetTransferStatus(self, request, context):
        #This function looks up a specific transfer ID in our logs to see if it was completed successfully or if it even exists.
        
        try:
            with self.lock:
                self.cursor.execute("SELECT status FROM transfers WHERE transfer_id=?", (request.transfer_id,))
                row = self.cursor.fetchone() #get transfer status
            if row:
                return database_pb2.GetTransferStatusResponse(status=row[0], found=True)
            else:
                 return database_pb2.GetTransferStatusResponse(status="UNKNOWN", found=False)
        except Exception as e:
             print(f"Error getting transfer status {request.transfer_id}: {e}")
             return database_pb2.GetTransferStatusResponse(status="ERROR", found=False)

def serve():
    #This is the main startup function for the Database Server. It opens the gRPC communication door so the banking business logic layer can save and load data.
    
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=10)) #create server
    database_pb2_grpc.add_DatabaseServiceServicer_to_server(DatabaseService(), server) #add service to server
    server.add_insecure_port('127.0.0.1:50052') #add port
    server.start()
    print("="*70)
    print("Database Server (Tier 3) is running on localhost:50052")
    print("Press Ctrl+C to stop the server")
    print("="*70)
    try:
        server.wait_for_termination()
    except KeyboardInterrupt:
        print("Stopping Database Server...")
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

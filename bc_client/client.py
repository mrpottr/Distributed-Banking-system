import grpc
import sys
import os
#imports necessary libraries to tun the program

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from proto import banking_pb2, banking_pb2_grpc

print("*"*70)
print("WELCOME TO THE DISTRIBUTED BANKING APPLICATION")
print("*"*70)
print("Login to your account to manage your finances securely.")
print("If you don't have an account, please register first.")
print("*"*70)

class BankingClient:
    """
    The BankingClient class is the tool our customers use to talk to the bank. It handles building the connection to the server and provides 
    easy-to-use functions for all banking activities.
    """
    def __init__(self, server_address='127.0.0.1:50051'):
        #This function creates server's communication port
        
        self.channel = grpc.insecure_channel(server_address)
        self.stub = banking_pb2_grpc.BankingServiceStub(self.channel)
        self.token = None
        self.username = None
    
    def register(self, username, password, initial_balance=0.0):
        #This function signs up a brand new user. It sends their chosen username, password, and any starting cash they have to the server to create an official account.
        
        try:
            request = banking_pb2.CreateAccountRequest(username=username, password=password, initial_balance=initial_balance)
            response = self.stub.CreateAccount(request) #create new user account
            if response.success:
                print(f"Account created successfully: {response.message}")
                return True
            else:
                print(f"Registration failed: {response.message}")
                return False
        except grpc.RpcError as e: 
            if e.code() == grpc.StatusCode.UNAVAILABLE:
                print(f"Error: Cannot connect to server. Please make sure the server is running on localhost:50051")
                print(f"Start the server by running: python application_server/banking_process.py")
            else:
                print(f"Error during registration: {e.details()}")
            return False
    
    def login(self, username, password=""):
        #This function is how users sign into their existing accounts. If the server recognizes the password, it gives back a security token that we'll 
        #use for all other requests to prove who we are.
        
        try:
            request = banking_pb2.LoginRequest(username=username, password=password)
            response = self.stub.Login(request)
            if response.success:
                self.token = response.token
                self.username = username
                self.password = password
                print(f"Login successful! Welcome {username}")
                return True
            else:
                print(f"Login failed: {response.message}")
                return False
        except grpc.RpcError as e:
            if e.code() == grpc.StatusCode.UNAVAILABLE:
                print(f"Error: Cannot connect to server. Please make sure the server is running on localhost:50051")
                print(f"Start the server by running: python application_server/banking_process.py")
            else:
                print(f"Error during login: {e.details()}")
            return False
    
    def get_balance(self):    
        #This function asks the server how much money is currently in the logged-in user's account and displays it clearly.
        
        if not self.token:
            print("Please login first")
            return
        try:
            request = banking_pb2.BalanceRequest(token=self.token)
            response = self.stub.GetBalance(request)
            print(f"Your current balance: ${response.balance:.2f}")
            return response.balance
        except grpc.RpcError as e:
            if e.code() == grpc.StatusCode.UNAVAILABLE:
                print(f"Error: Cannot connect to server. Please make sure the server is running.")
            else:
                print(f"Error getting balance: {e.details()}")
    
    def deposit(self, amount):
        #When a user wants to add money, this function tells the server the amount. It also shows the updated balance once the deposit is approved.
        
        if not self.token:
            print("Please login first")
            return
        try: 
            request = banking_pb2.DepositRequest(token=self.token, amount=amount)
            response = self.stub.Deposit(request)
            if response.success:
                print(f"Deposit successful! New balance: ${response.balance:.2f}")
            else:
                print("Deposit failed")
        except grpc.RpcError as e:
            if e.code() == grpc.StatusCode.UNAVAILABLE:
                print(f"Error: Cannot connect to server. Please make sure the server is running.")
            else:
                print(f"Error during deposit: {e.details()}")
    
    def withdraw(self, amount):
        #This function sends a request to the server to take money out of the account. It'll let the user know if they don't have enough funds to cover the withdrawal and the fee.
        
        if not self.token:
            print("Please login first")
            return
        try:
            request = banking_pb2.WithdrawRequest(token=self.token, amount=amount) 
            response = self.stub.Withdraw(request)
            if response.success:
                print(f"Withdrawal successful! New balance: ${response.balance:.2f}")
            else:
                print("Withdrawal failed - insufficient funds")
        except grpc.RpcError as e:
            if e.code() == grpc.StatusCode.UNAVAILABLE:
                print(f"Error: Cannot connect to server. Please make sure the server is running.")
            else:
                print(f"Error during withdrawal: {e.details()}")
    
    def transfer(self, receiver, amount):
        #The transfer function moves money to another user. It also shows a unique Transfer ID so the user can track the payment later.
        
        if not self.token:
            print("Please login first")
            return
        try:
            request = banking_pb2.TransferRequestInternal(token=self.token, receiver=receiver, amount=amount)
            response = self.stub.Transfer(request)
            if response.success:
                print(f"Transfer successful! New balance: ${response.balance:.2f}")
                print(f"Transfer ID: {response.transfer_id}")
                print(f"Calculated Fee: ${response.fee:.2f}")
            else:
                print("Transfer failed")
        except grpc.RpcError as e:
            if e.code() == grpc.StatusCode.UNAVAILABLE:
                print(f"Error: Cannot connect to server. Please make sure the server is running.")
            else:
                print(f"Error during transfer: {e.details()}")
    
    def get_transfer_status(self, transfer_id):
        #This function uses a Transfer ID to find out if a specific money move was completed or if there was an issue.
        
        try:
            request = banking_pb2.TransferStatusRequest(transfer_id=transfer_id)
            response = self.stub.GetTransferStatus(request)
            print(f"Transfer ID: {transfer_id} | Status: {response.status}")
        except grpc.RpcError as e:
            print(f"Error getting status: {e.details()}")

    def logout(self):
        #Logging out simply clears our session token and forgets who was the user, taking the user back to the main login screen.
        
        self.token = None
        self.username = None
        print("Logged out successfully")
    
    def close(self):
        #This function closes the application when the application is finished, we close the communication channel to the server to clean up resources.
        
        self.channel.close()

def main():
    #This function provides facilites to kick off user interface through command line while guiding user via list of menu options
    
    client = BankingClient()
    
    class main_menu():
        #The main_menu handles the very first screen a user sees, where they can choose to register, login, or simply quit the app.
        
        def __init__(self):
            #Prepares the initial state of the main menu.
            
            self.running = True
            self.second_menu = None

        def display_menu(self):    
            #this function prints out the options for the landing menu.
            
            print("\n--- Main Menu ---")
            print("1. Register")
            print("2. Login")
            print("3. Exit")

        def run(self):
            #The main loop for our landing page. It waits for user input and navigates them to the registration or login screens accordingly.
            
            while self.running:
                self.display_menu()
                choice = input("Select an option (1-3): ")

                if choice == '1':
                    print("\n--- Register New Account ---")
                    username = input("Enter username: ")
                    password = input("Enter password: ")
                    confirm_password = input("Confirm password: ")
                    
                    if not password.strip():
                        print("Error: Password cannot be empty or only whitespace")
                        continue
                        
                    if password != confirm_password:
                        print("Error: Passwords do not match")
                        continue
                        
                    initial_balance_str = input("Enter initial balance (default 0): ")
                    try:
                        initial_balance = float(initial_balance_str) if initial_balance_str.strip() else 0.0
                    except ValueError:
                        print("Invalid balance amount. Defaulting to 0.0")
                        initial_balance = 0.0
                    
                    if client.register(username, password, initial_balance):
                        pass
                elif choice == '2':
                    username = input("Enter username: ")
                    password = input("Enter password: ")
                    
                    if client.login(username, password):
                        self.second_menu = SecondMenu()
                        self.second_menu.run()
                elif choice == '3':
                    print("Exiting the application. Goodbye!")
                    self.running = False
                    break
                else:
                    print("Invalid choice. Please select a valid option.")

    class SecondMenu():    
        #Once logged in, users see the SecondMenu. It contains all the actual banking features like checking balances and sending money.
        
        def __init__(self):
            #this function sets up the banking menu state.
            
            self.running = True

        def display_menu(self):
            #Prints out the list of banking operations available to the logged-in user.
            
            print("\n--- Banking Menu ---")
            print("1. Check Balance")
            print("2. Deposit Funds")
            print("3. Withdraw Funds")
            print("4. Transfer Funds")
            print("5. Check Transfer Status")
            print("6. Logout")

        def run(self):
            #The main loop for the banking dashboard. It stays active as long as the user is logged in, processing their requests one by one.
            
            while self.running:
                self.display_menu()
                choice = input("Select an option (1-6): ")

                if choice == '1':
                    client.get_balance()
                elif choice == '2':
                    amount = input("Enter amount to deposit: ")
                    try:
                        client.deposit(float(amount))
                    except ValueError:
                        print("Invalid amount")
                elif choice == '3':
                    amount = input("Enter amount to withdraw: ")
                    try:
                        client.withdraw(float(amount))
                    except ValueError:
                        print("Invalid amount")
                elif choice == '4':
                    receiver = input("Enter receiver username: ")
                    amount = input("Enter amount to transfer: ")
                    try:
                        client.transfer(receiver, float(amount))
                    except ValueError:
                        print("Invalid amount")
                elif choice == '5':
                    transfer_id = input("Enter Transfer ID: ")
                    client.get_transfer_status(transfer_id)
                elif choice == '6':
                    print("Logging out...")
                    client.logout()
                    self.running = False
                    break
                else:
                    print("Invalid choice. Please select a valid option.")

    menu = main_menu()
    menu.run()
    client.close()

if __name__ == "__main__":
    main()

"""
Student ID: 10696409
Student Name: Minindu Baranasuriya
Unit Id: CSI3344
Unit Name: Distributed Systems
Assignment 2: Banking System with gRPC
Submitted to: Mr. Dammike Mendis
"""
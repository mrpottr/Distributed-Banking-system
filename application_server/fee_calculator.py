import math

def calculate_fee(amount):
    """
    This function calculates a transaction fee based on the amount of money being processed. It follows a tiered structure: smaller 
    amounts have no fee, while larger amounts attract a small percentage charge, capped at a maximum limit for each tier.
    """
    amount = round(float(amount), 2)

    if amount <= 2000.00:
        return 0.00
    elif amount <= 10000.00:
        fee = amount * 0.0025
        return round(min(fee, 20.00), 2)
    elif amount <= 20000.00:
        fee = amount * 0.0020
        return round(min(fee, 25.00), 2)
    elif amount <= 50000.00:
        fee = amount * 0.00125
        return round(min(fee, 40.00), 2)
    elif amount <= 100000.00:
        fee = amount * 0.0008
        return round(min(fee, 50.00), 2)
    else:
        fee = amount * 0.0005
        return round(min(fee, 100.00), 2)
    
"""
Student ID: 10696409
Student Name: Minindu Baranasuriya
Unit Id: CSI3344
Unit Name: Distributed Systems
Assignment 2: Banking System with gRPC
Submitted to: Mr. Dammike Mendis
"""

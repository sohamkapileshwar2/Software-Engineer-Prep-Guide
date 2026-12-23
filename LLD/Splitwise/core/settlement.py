from typing import Dict, Optional

class Settlement:

    def __init__(self, id, amount, description, payer_id, receiver_id):
        self.id = id
        self.amount = amount
        self.description = description
        self.payer_id = payer_id
        self.receiver_id = receiver_id
    

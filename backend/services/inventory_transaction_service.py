from backend.models.inventory_transaction import (
    InventoryTransaction
)


def create_transaction(
        db,
        inventory_item_id,
        transaction_type,
        quantity,
        reference="",
        commit=True
):
    """
    Record a stock movement.

    Pass commit=False when the caller commits (so the movement is saved
    together with the stock change and whatever else is in the same
    transaction).
    """


    transaction = (
        InventoryTransaction(
            inventory_item_id=inventory_item_id,
            transaction_type=transaction_type,
            quantity=quantity,
            reference=reference
        )
    )

    db.add(transaction)

    if commit:
        db.commit()
        db.refresh(transaction)
    else:
        db.flush()

    return transaction


def get_all_transactions(db):

    return (
        db.query(
            InventoryTransaction
        )
        .order_by(
            InventoryTransaction.created_at.desc()
        )
        .all()
    )
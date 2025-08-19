from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from db import get_db
from models.user import User
from typing import List
from schemas.schemas import UserUpdate
from schemas.user import UserOut
from models.order_modals import Order, CakeOrder, RejectedCakeOrder, DesignerCakeOrder


router = APIRouter()

# Get all stores
@router.get("/all-stores", response_model=List[UserOut])
def get_all_stores(db: Session = Depends(get_db)):
    return db.query(User).filter(User.role.in_(["STORE", "MAIN_STORE"])).all()


# Get all factories
@router.get("/all-factories", response_model=List[UserOut])
def get_all_factories(db: Session = Depends(get_db)):
    return db.query(User).filter(User.role == "FACTORY").all()

@router.put("/update-store/{store_id}", response_model=UserOut, tags=["Stores"])
def update_store(store_id: int, updated_data: UserUpdate, db: Session = Depends(get_db)):
    store = db.query(User).filter(User.id == store_id, User.role.in_(["STORE", "MAIN_STORE"])).first()
    if not store:
        raise HTTPException(status_code=404, detail="Store not found")

    for key, value in updated_data.dict(exclude_unset=True).items():
        setattr(store, key, value)

    db.commit()
    db.refresh(store)
    return store

@router.delete("/delete-store/{store_id}", tags=["Stores"])
def delete_store(store_id: int, db: Session = Depends(get_db)):
    store = db.query(User).filter(User.id == store_id).first()
    if not store:
        raise HTTPException(status_code=404, detail="Store not found")

    # 1. Get all orders placed by this user
    orders = db.query(Order).filter(Order.user_id == store_id).all()
    order_ids = [order.id for order in orders]

    # 2. For each order → copy cakes to rejected_cake_orders
    for order in orders:
        cake_items = db.query(CakeOrder).filter(CakeOrder.order_id == order.id).all()
        for cake in cake_items:
            rejected = RejectedCakeOrder(
                original_order_id=order.id,
                cake_name=cake.cake_name,
                weight=cake.weight,
                price=cake.price,
                quantity=cake.quantity,
                factory_id=cake.factory_id,
                user_id=cake.user_id,
                rejected_at=datetime.utcnow(),
                order_id=cake.order_id
            )
            db.add(rejected)

    # 3. Delete child rows
    db.query(CakeOrder).filter(CakeOrder.order_id.in_(order_ids)).delete(synchronize_session=False)
    db.query(Order).filter(Order.id.in_(order_ids)).delete(synchronize_session=False)

    # 4. Delete from other linked tables if needed
    db.query(DesignerCakeOrder).filter(DesignerCakeOrder.user_id == store_id).delete(synchronize_session=False)

    # 5. Finally delete the user/store
    db.delete(store)
    db.commit()

    return {"detail": "Store deleted and data moved to rejected_cake_orders"}

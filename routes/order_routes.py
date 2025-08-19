from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Body, Depends, HTTPException, Path, UploadFile, File, Query
from sqlalchemy.orm import Session
from sqlalchemy import extract, func
from db import get_db
from models.user import User
from models.order_modals import Cake, CakeOrder, DesignerCakeOrder, FactoryProduct, Order, RejectedCakeOrder
from schemas.order_schemas import CakeOrderCreate, CakeOut, MultiCakeOrderCreate, CakeCreate
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from jose import jwt, JWTError
import csv
from io import StringIO
import pytz
IST = pytz.timezone("Asia/Kolkata")


router = APIRouter()
SECRET_KEY = "supersecretkey"
ALGORITHM = "HS256"

oauth2_scheme = HTTPBearer()

def get_current_user(
    token: HTTPAuthorizationCredentials = Depends(oauth2_scheme),
    db: Session = Depends(get_db)
) -> User:
    try:
        payload = jwt.decode(token.credentials, SECRET_KEY, algorithms=[ALGORITHM])
        phone = payload.get("sub")
        if not phone:
            raise HTTPException(status_code=401, detail="Invalid token")
        user = db.query(User).filter(User.phone_number == phone).first()
        if not user:
            raise HTTPException(status_code=404, detail="User not found")
        return user
    except JWTError:
        raise HTTPException(status_code=401, detail="Invalid token")

@router.post("/add-cake")
def add_cake(
    data: CakeCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    # ✅ Removed role restriction
    cake = Cake(
        name=data.name,
        weight=data.weight,
        price=data.price,
        category=data.category
    )
    db.add(cake)
    db.commit()
    db.refresh(cake)
    return {"message": "Cake added successfully", "cake": cake.name}


@router.post("/get-cake-price")
def get_cake_price(data: CakeOrderCreate, db: Session = Depends(get_db)):
    query = db.query(Cake).filter(
        Cake.name.ilike(data.cake_name),
        Cake.weight == data.weight
    )

    if data.category:
        query = query.filter(Cake.category == data.category)

    cake = query.first()
    if not cake:
        raise HTTPException(status_code=404, detail="Cake not found for the selected weight")

    return {
        "cake_name": cake.name,
        "weight": cake.weight,
        "price": cake.price,
        "category": cake.category
    }


@router.get("/cakes", response_model=List[CakeOut])
def get_all_cakes(db: Session = Depends(get_db)):
    return db.query(Cake).all()

@router.put("/cake/{cake_id}/update-price")
def update_cake_price(
    cake_id: int = Path(..., description="Cake ID"),
    new_price: float = Body(..., embed=True),
    new_category: Optional[str] = Body(None, embed=True),

    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    # ✅ Removed role restriction
    cake = db.query(Cake).filter(Cake.id == cake_id).first()
    if not cake:
        raise HTTPException(status_code=404, detail="Cake not found")

    cake.price = new_price
    if new_category:
        cake.category = new_category

    db.commit()
    db.refresh(cake)

    return {
        "message": "Cake updated successfully",
        "cake": {
            "id": cake.id,
            "name": cake.name,
            "weight": cake.weight,
            "new_price": cake.price,
            "category": cake.category
        }
    }



@router.delete("/cake/{cake_id}/delete")
def delete_cake(
    cake_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    # ✅ Removed role check – allow both MAIN_STORE and STORE
    cake = db.query(Cake).filter(Cake.id == cake_id).first()
    if not cake:
        raise HTTPException(status_code=404, detail="Cake not found")

    db.delete(cake)
    db.commit()
    return {"message": f"Cake '{cake.name}' (weight: {cake.weight} lb) deleted"}


@router.post("/bulk-upload-cakes")
def bulk_upload_cakes(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    if current_user.role != "MAIN_STORE":
        raise HTTPException(status_code=403, detail="Only MAIN_STORE can upload cakes")

    if not file.filename.endswith(".csv"):
        raise HTTPException(status_code=400, detail="Only CSV files are allowed")

    content = file.file.read().decode("utf-8")
    reader = csv.DictReader(StringIO(content))

    added = []
    for row in reader:
        name = row.get("name")
        weight = int(row.get("weight", 0))
        price = float(row.get("price", 0))

        if not name or weight not in [1, 2, 3] or price <= 0:
            continue  # Skip invalid rows

        existing = db.query(Cake).filter(Cake.name == name, Cake.weight == weight).first()
        if existing:
            continue  # Skip duplicates

        new_cake = Cake(name=name, weight=weight, price=price)
        db.add(new_cake)
        added.append(f"{name} ({weight} lb)")

    db.commit()
    return {
        "message": f"{len(added)} cakes added successfully",
        "cakes": added
    }

@router.post("/order-cake")
def place_cake_order(
    data: MultiCakeOrderCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    if current_user.role not in ["MAIN_STORE", "STORE"]:
        raise HTTPException(status_code=403, detail="Only stores can order cakes")

    # Create the main order
    main_order = Order(user_id=current_user.id)
    db.add(main_order)
    db.commit()
    db.refresh(main_order)

    results = []
    for item in data.orders:
        factory = None
        if item.factory_id:
            factory = db.query(User).filter(User.id == item.factory_id, User.role == "FACTORY").first()
            if not factory:
                results.append({
                    "cake": item.cake_name,
                    "weight": item.weight,
                    "error": "Factory not found"
                })
                continue

        cake = db.query(Cake).filter(
            Cake.name.ilike(item.cake_name),
            Cake.weight == item.weight
        ).first()
        if not cake:
            results.append({
                "cake": item.cake_name,
                "weight": item.weight,
                "error": "Cake not found for selected weight"
            })
            continue

        cake_order = CakeOrder(
            order_id=main_order.id,  # Link to main order
            user_id=current_user.id,
            factory_id=factory.id if factory else None,
            cake_name=cake.name,
            weight=cake.weight,
            price=cake.price,
            quantity=item.quantity,
            order_status="PLACED"
        )
        db.add(cake_order)
        db.commit()
        db.refresh(cake_order)

        result = {
            "cake_order_id": cake_order.id,
            "cake": cake.name,
            "weight": cake.weight,
            "price": cake.price,
            "quantity": item.quantity,
            "order_status": cake_order.order_status
        }
        if factory:
            result["factory"] = factory.name
        results.append(result)

    return {
        "main_order_id": main_order.id,
        "orders": results
    }

@router.get("/orders")
def get_all_orders(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
) -> Any:
    # Remove role-based filtering so everyone can see all orders
    orders = db.query(Order).all()
    results = []
    for order in orders:
        cakes = []
        for cake_order in order.cake_orders:
            cakes.append({
                "cake_order_id": cake_order.id,
                "cake_name": cake_order.cake_name,
                "weight": cake_order.weight,
                "price": cake_order.price,
                "quantity": cake_order.quantity,
                "order_status": cake_order.order_status,
                "factory_id": cake_order.factory_id,
                "user_id": cake_order.user_id
            })
        results.append({
            "main_order_id": order.id,
            "created_at": order.created_at,
            "status": order.status,
            "cakes": cakes
        })
    return results


@router.put("/orders/{order_id}/update-quantity")
def update_order_quantity(
    order_id: int,
    new_quantity: int = Body(..., embed=True),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    order = db.query(CakeOrder).filter(CakeOrder.id == order_id).first()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    # Authorization logic
    if current_user.role == "STORE" and order.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not authorized to update this order")

    if current_user.role not in ["MAIN_STORE", "STORE", "FACTORY"]:
        raise HTTPException(status_code=403, detail="Not authorized to update this order")

    order.quantity = new_quantity
    db.commit()
    db.refresh(order)

    return {
        "order_id": order.id,
        "cake_name": order.cake_name,
        "quantity": order.quantity,
        "message": "Order quantity updated"
    }



@router.put("/orders/{cake_order_id}/accept")
def accept_cake_order(
    cake_order_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    if current_user.role != "FACTORY":
        raise HTTPException(status_code=403, detail="Only FACTORY can accept orders")

    cake_order = db.query(CakeOrder).filter(CakeOrder.id == cake_order_id).first()
    if not cake_order:
        raise HTTPException(status_code=404, detail="Cake order not found")

    if cake_order.factory_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not authorized to accept this order")

    # 🧠 Find matching product in factory stock
    product = db.query(FactoryProduct).filter_by(
        factory_id=current_user.id,
        name=cake_order.cake_name,
        weight=cake_order.weight
    ).first()

    if not product:
        raise HTTPException(status_code=404, detail="Matching product not found in factory stock")

    if product.quantity < cake_order.quantity:
        raise HTTPException(status_code=400, detail="Not enough stock available")

    # ✅ Decrease stock
    product.quantity -= cake_order.quantity

    # ✅ Accept order
    cake_order.order_status = "ACCEPTED"
    db.commit()
    db.refresh(cake_order)

    return {
        "main_order_id": cake_order.order_id,
        "cake_order_id": cake_order.id,
        "status": cake_order.order_status,
        "remaining_stock": product.quantity,
        "message": "Cake order accepted and stock updated"
    }


@router.put("/orders/{main_order_id}/accept-all")
def accept_all_cake_orders(
    main_order_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    # Only FACTORY can accept orders
    if current_user.role != "FACTORY":
        raise HTTPException(status_code=403, detail="Only FACTORY can accept orders")

    # Get all cake orders for this main order assigned to this factory and not already accepted/rejected
    cake_orders = db.query(CakeOrder).filter(
        CakeOrder.order_id == main_order_id,
        CakeOrder.factory_id == current_user.id,
        CakeOrder.order_status == "PLACED"
    ).all()

    if not cake_orders:
        raise HTTPException(status_code=404, detail="No cake orders to accept for this main order and factory")

    accepted_ids = []
    for cake_order in cake_orders:
        cake_order.order_status = "ACCEPTED"
        db.commit()
        db.refresh(cake_order)
        accepted_ids.append(cake_order.id)

    return {
        "main_order_id": main_order_id,
        "accepted_orders": accepted_ids,
        "message": f"{len(accepted_ids)} cake orders accepted by factory"
    }

@router.put("/orders/{cake_order_id}/reject")
def reject_cake_order(
    cake_order_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    if current_user.role != "FACTORY":
        raise HTTPException(status_code=403, detail="Only FACTORY can reject orders")

    cake_order = db.query(CakeOrder).filter(CakeOrder.id == cake_order_id).first()
    if not cake_order:
        raise HTTPException(status_code=404, detail="Cake order not found")

    if cake_order.factory_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not authorized to reject this order")

    # ✅ Ensure cake_order.order is loaded
    main_order_id = cake_order.order_id
    if not main_order_id:
        raise HTTPException(status_code=400, detail="Main order ID is missing")

    # Save rejected order to separate table
    rejected = RejectedCakeOrder(
        original_order_id=cake_order.id,
        order_id=main_order_id,
        cake_name=cake_order.cake_name,
        weight=str(cake_order.weight),  # convert to string if needed
        price=cake_order.price,
        quantity=cake_order.quantity,
        factory_id=cake_order.factory_id,
        user_id=cake_order.user_id
    )
    db.add(rejected)
    db.delete(cake_order)
    db.commit()

    return {
        "main_order_id": main_order_id,
        "cake_order_id": cake_order.id,
        "status": "REJECTED",
        "message": "Cake order rejected and moved to archive"
    }


@router.get("/orders/rejected")
def get_rejected_orders(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    if current_user.role not in ["MAIN_STORE", "FACTORY"]:
        raise HTTPException(status_code=403, detail="Not authorized")

    rejected_orders = db.query(RejectedCakeOrder).all()

    return [
        {
            "main_order_id": order.order_id,               # ✅ Main order ID
            "cake_order_id": order.original_order_id,      # ID of cake order before rejection
            "cake_name": order.cake_name,
            "weight": order.weight,
            "price": order.price,
            "quantity": order.quantity,
            "user_id": order.user_id,
            "factory_id": order.factory_id,
            "rejected_at": order.rejected_at.strftime("%Y-%m-%d %H:%M:%S")
        }
        for order in rejected_orders
    ]


@router.put("/orders/{main_order_id}/ship")
def ship_cake_orders(
    main_order_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    # Only FACTORY can ship orders
    if current_user.role != "FACTORY":
        raise HTTPException(status_code=403, detail="Only FACTORY can ship orders")

    # Get all cake orders for this main order assigned to this factory
    cake_orders = db.query(CakeOrder).filter(
        CakeOrder.order_id == main_order_id,
        CakeOrder.factory_id == current_user.id,
        CakeOrder.order_status == "ACCEPTED"
    ).all()

    if not cake_orders:
        raise HTTPException(status_code=404, detail="No cake orders to ship for this main order and factory")

    for cake_order in cake_orders:
        cake_order.order_status = "SHIPPED"
        db.commit()
        db.refresh(cake_order)

    return {
        "main_order_id": main_order_id,
        "shipped_orders": [co.id for co in cake_orders],
        "message": f"{len(cake_orders)} cake orders shipped by factory"
    }

@router.put("/orders/{cake_order_id}/receive")
def receive_cake_order(
    cake_order_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    # Only MAIN_STORE or STORE can receive orders
    if current_user.role not in ["MAIN_STORE", "STORE"]:
        raise HTTPException(status_code=403, detail="Only MAIN_STORE or STORE can receive orders")

    cake_order = db.query(CakeOrder).filter(CakeOrder.id == cake_order_id).first()
    if not cake_order:
        raise HTTPException(status_code=404, detail="Cake order not found")

    # Only allow the user who placed the order or MAIN_STORE to receive
    if current_user.role == "STORE" and cake_order.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not authorized to receive this order")

    cake_order.order_status = "RECEIVED"
    db.commit()
    db.refresh(cake_order)
    return {
        "main_order_id": cake_order.order_id,
        "cake_order_id": cake_order.id,
        "status": cake_order.order_status,
        "message": "Cake order marked as received"
    }

@router.put("/orders/{cake_order_id}/receive-with-condition")
def receive_cake_order_with_condition(
    cake_order_id: int,
    new_quantity: int = Body(..., embed=True),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    # Only MAIN_STORE or STORE can receive orders
    if current_user.role not in ["MAIN_STORE", "STORE"]:
        raise HTTPException(status_code=403, detail="Only MAIN_STORE or STORE can receive orders")

    cake_order = db.query(CakeOrder).filter(CakeOrder.id == cake_order_id).first()
    if not cake_order:
        raise HTTPException(status_code=404, detail="Cake order not found")

    # Only allow the user who placed the order or MAIN_STORE to receive
    if current_user.role == "STORE" and cake_order.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not authorized to receive this order")

    cake_order.quantity = new_quantity
    cake_order.order_status = "RECEIVED_WITH_CONDITION"
    db.commit()
    db.refresh(cake_order)
    return {
        "main_order_id": cake_order.order_id,
        "cake_order_id": cake_order.id,
        "quantity": cake_order.quantity,
        "status": cake_order.order_status,
        "message": "Cake order marked as received with condition and quantity updated"
    }

@router.get("/analytics/store-orders-received")
def store_orders_received_analytics(
    store_id: int = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    if current_user.role not in ["STORE", "MAIN_STORE"]:
        raise HTTPException(status_code=403, detail="Not authorized to view this analytics")

    now = datetime.utcnow()
    periods = {
        "1_day": now - timedelta(days=1),
        "3_days": now - timedelta(days=3),
        "1_week": now - timedelta(weeks=1),
        "1_month": now - timedelta(days=30),
        "1_year": now - timedelta(days=365),
    }

    results = []

    # If store_id is provided, MAIN_STORE can view analytics for any store
    if store_id is not None:
        store = db.query(User).filter(User.id == store_id, User.role.in_(["STORE", "MAIN_STORE"])).first()
        if not store:
            raise HTTPException(status_code=404, detail="Store not found")
        store_result = {"store_id": store.id, "store_name": store.name, "periods": {}}
        for label, start_time in periods.items():
            query = db.query(CakeOrder).filter(
                CakeOrder.user_id == store.id,
                CakeOrder.order_status.in_(["RECEIVED", "RECEIVED_WITH_CONDITION"]),
                CakeOrder.order.has(Order.created_at >= start_time)
            )
            count = query.count()
            earning = sum([co.price * co.quantity for co in query.all()])
            store_result["periods"][label] = {
                "orders_received": count,
                "total_earning": earning
            }
        results.append(store_result)
        return results

    # If STORE or MAIN_STORE wants to see their own analytics
    if current_user.role in ["STORE", "MAIN_STORE"]:
        store_id_self = current_user.id
        store_name = current_user.name
        store_result = {"store_id": store_id_self, "store_name": store_name, "periods": {}}
        for label, start_time in periods.items():
            query = db.query(CakeOrder).filter(
                CakeOrder.user_id == store_id_self,
                CakeOrder.order_status.in_(["RECEIVED", "RECEIVED_WITH_CONDITION"]),
                CakeOrder.order.has(Order.created_at >= start_time)
            )
            count = query.count()
            earning = sum([co.price * co.quantity for co in query.all()])
            store_result["periods"][label] = {
                "orders_received": count,
                "total_earning": earning
            }
        results.append(store_result)

    # If MAIN_STORE wants analytics for all stores (excluding itself)
    if current_user.role == "MAIN_STORE" and store_id is None:
        stores = db.query(User).filter(User.role.in_(["STORE", "MAIN_STORE"])).all()
        for store in stores:
            if store.id == current_user.id:
                continue
            store_result = {"store_id": store.id, "store_name": store.name, "periods": {}}
            for label, start_time in periods.items():
                query = db.query(CakeOrder).filter(
                    CakeOrder.user_id == store.id,
                    CakeOrder.order_status.in_(["RECEIVED", "RECEIVED_WITH_CONDITION"]),
                    CakeOrder.order.has(Order.created_at >= start_time)
                )
                count = query.count()
                earning = sum([co.price * co.quantity for co in query.all()])
                store_result["periods"][label] = {
                    "orders_received": count,
                    "total_earning": earning
                }
            results.append(store_result)

    return results

@router.get("/invoice-report", response_model=Dict)
def get_invoice_report(
    month: int = Query(None, ge=1, le=12),
    year: int = Query(None, ge=2000),
    db: Session = Depends(get_db)
):
    # Regular orders grouped by date
    regular_orders = (
        db.query(
            func.date(Order.created_at).label("date"),
            func.count(CakeOrder.id).label("regular_order_count"),
            func.sum(CakeOrder.price * CakeOrder.quantity).label("total_price")
        )
        .join(CakeOrder, CakeOrder.order_id == Order.id)
        .filter(extract("month", Order.created_at) == month)
        .filter(extract("year", Order.created_at) == year)
        .group_by(func.date(Order.created_at))
        .all()
    )

    # Designer orders grouped by date
    designer_orders = (
        db.query(
            func.date(DesignerCakeOrder.created_at).label("date"),
            func.count(DesignerCakeOrder.id).label("designer_order_count"),
            func.sum(DesignerCakeOrder.price * DesignerCakeOrder.quantity).label("total_price")
        )
        .filter(extract("month", DesignerCakeOrder.created_at) == month)
        .filter(extract("year", DesignerCakeOrder.created_at) == year)
        .group_by(func.date(DesignerCakeOrder.created_at))
        .all()
    )

    # Rejected orders grouped by date
    rejected_orders = (
        db.query(
            func.date(RejectedCakeOrder.rejected_at).label("date"),
            func.count(RejectedCakeOrder.id).label("rejected_order_count"),
            func.sum(RejectedCakeOrder.price * RejectedCakeOrder.quantity).label("total_price")
        )
        .filter(extract("month", RejectedCakeOrder.rejected_at) == month)
        .filter(extract("year", RejectedCakeOrder.rejected_at) == year)
        .group_by(func.date(RejectedCakeOrder.rejected_at))
        .all()
    )

    return {
        "month": month,
        "year": year,
        "summary": {
            "regular_orders": [
                {
                    "date": str(row.date),
                    "count": row.regular_order_count,
                    "total_price": float(row.total_price or 0)
                } for row in regular_orders
            ],
            "designer_orders": [
                {
                    "date": str(row.date),
                    "count": row.designer_order_count,
                    "total_price": float(row.total_price or 0)
                } for row in designer_orders
            ],
            "rejected_orders": [
                {
                    "date": str(row.date),
                    "count": row.rejected_order_count,
                    "total_price": float(row.total_price or 0)
                } for row in rejected_orders
            ],
        }
    }

@router.get("/orders/combined-orders-public")
def get_combined_orders_public(
    store_id: int = Query(...),
    db: Session = Depends(get_db)
):
    std_orders = (
        db.query(Order)
        .filter(Order.user_id == store_id)
        .all()
    )

    designer_orders = (
        db.query(DesignerCakeOrder)
        .filter(DesignerCakeOrder.user_id == store_id)
        .filter(DesignerCakeOrder.order_status == "RECEIVED")
        .all()
    )

    return {
        "standard_orders": [
            {
                "order_id": o.id,
                "created_at": o.created_at.strftime("%Y-%m-%d %H:%M:%S") if o.created_at else None,
                "cakes": [
                    {
                        "cake_name": cake.cake_name,
                        "weight": cake.weight,
                        "price": cake.price,
                        "quantity": cake.quantity,
                        "order_status": cake.order_status
                    }
                    for cake in o.cake_orders
                    if cake.order_status == "RECEIVED"
                ]
            }
            for o in std_orders
            if any(cake.order_status == "RECEIVED" for cake in o.cake_orders)  # ✅ only include orders with RECEIVED cakes
        ],
        "designer_orders": [
            {
                "designer_order_id": d.id,
                "theme": d.theme,
                "weight": d.weight,
                "price": d.price,
                "quantity": d.quantity,
                "message_on_cake": d.message_on_cake,
                "design_image": d.image_url,
                "print_image": d.print_image_url,
                "audio_instruction": d.audio_url,
                "order_status": d.order_status,
                "created_at": d.created_at.strftime("%Y-%m-%d %H:%M:%S") if d.created_at else None
            }
            for d in designer_orders
        ]
    }



@router.post("/factory/add-cake")
def factory_add_cake(
    data: CakeCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    if current_user.role != "FACTORY":
        raise HTTPException(status_code=403, detail="Only FACTORY can add cakes")

    cake = Cake(
        name=data.name,
        weight=data.weight,
        price=data.price,
        category=data.category
    )
    db.add(cake)
    db.commit()
    db.refresh(cake)

    return {"message": "Factory cake added", "cake": cake.name}

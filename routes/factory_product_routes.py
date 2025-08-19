from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from models.order_modals import FactoryProduct
from models.user import User
from db import get_db
from routes.order_routes import get_current_user

router = APIRouter()

@router.post("/factory/product/add")
def add_product(
    name: str,
    category: str,
    weight: str,
    price: float,
    quantity: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    if current_user.role != "FACTORY":
        raise HTTPException(status_code=403, detail="Only FACTORY can add products")

    product = FactoryProduct(
        factory_id=current_user.id,
        name=name,
        category=category,
        weight=weight,
        price=price,
        quantity=quantity
    )
    db.add(product)
    db.commit()
    db.refresh(product)
    return {"message": "Product added", "product_id": product.id}


@router.get("/factory/products")
def get_factory_products(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    if current_user.role != "FACTORY":
        raise HTTPException(status_code=403, detail="Only FACTORY can view their products")

    return db.query(FactoryProduct).filter(FactoryProduct.factory_id == current_user.id).all()


@router.put("/factory/product/{product_id}/update")
def update_product(
    product_id: int,
    name: str = None,
    category: str = None,
    weight: str = None,
    price: float = None,
    quantity: int = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    product = db.query(FactoryProduct).filter(
        FactoryProduct.id == product_id,
        FactoryProduct.factory_id == current_user.id
    ).first()
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")

    if name: product.name = name
    if category: product.category = category
    if weight: product.weight = weight
    if price is not None: product.price = price
    if quantity is not None: product.quantity = quantity

    db.commit()
    return {"message": "Product updated", "product_id": product.id}


@router.delete("/factory/product/{product_id}/delete")
def delete_product(
    product_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    product = db.query(FactoryProduct).filter(
        FactoryProduct.id == product_id,
        FactoryProduct.factory_id == current_user.id
    ).first()
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")

    db.delete(product)
    db.commit()
    return {"message": "Product deleted"}

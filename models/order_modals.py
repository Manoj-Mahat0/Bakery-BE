from sqlalchemy import Column, Integer, String, Float, ForeignKey, DateTime
from sqlalchemy.orm import relationship
from db import Base
from datetime import datetime

class Order(Base):
    __tablename__ = "orders"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"))
    created_at = Column(DateTime, default=datetime.utcnow)
    status = Column(String(50), default="PLACED")  # ✅ Length added

    user = relationship("User")
    cake_orders = relationship("CakeOrder", back_populates="order")


class CakeOrder(Base):
    __tablename__ = "cake_orders"

    id = Column(Integer, primary_key=True, index=True)
    order_id = Column(Integer, ForeignKey("orders.id"))  # Link to Order
    user_id = Column(Integer, ForeignKey("users.id"))
    factory_id = Column(Integer, ForeignKey("users.id"), nullable=True)

    cake_name = Column(String(100))  # ✅ Length added
    weight = Column(Integer)
    price = Column(Float)
    quantity = Column(Integer, nullable=False, default=1)
    order_status = Column(String(50), default="PLACED")  # ✅ Length added

    order = relationship("Order", back_populates="cake_orders")
    user = relationship("User", foreign_keys=[user_id], back_populates="orders", lazy="joined")
    factory = relationship("User", foreign_keys=[factory_id], lazy="joined")


class Cake(Base):
    __tablename__ = "cakes"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), index=True, nullable=False)  # ✅ Length added
    weight = Column(String, nullable=False)  # 👈 changed from Float to String
    price = Column(Float, nullable=False)
    category = Column(String(50), nullable=False)  # ✅ NEW FIELD



class DesignerCakeOrder(Base):
    __tablename__ = "designer_cake_orders"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"))
    factory_id = Column(Integer, ForeignKey("users.id"))

    theme = Column(String(100), nullable=False)             # ✅ Length added
    message_on_cake = Column(String(255))                   # ✅ Length added
    image_url = Column(String(255), nullable=True)          # ✅ Optional
    print_image_url = Column(String(255), nullable=False)   # ✅ Required
    audio_url = Column(String(255), nullable=True)          # ✅ Optional
    created_at = Column(DateTime, default=datetime.utcnow)
    weight = Column(Float, nullable=False)
    price = Column(Float, nullable=False)
    quantity = Column(Integer, default=1)
    order_status = Column(String(50), default="PLACED")     # ✅ Length added

    user = relationship("User", foreign_keys=[user_id])
    factory = relationship("User", foreign_keys=[factory_id])

class RejectedCakeOrder(Base):
    __tablename__ = "rejected_cake_orders"

    id = Column(Integer, primary_key=True, index=True)
    original_order_id = Column(Integer, nullable=False)  # CakeOrder ID
    order_id = Column(Integer, nullable=False)           # 🆕 Main Order ID
    cake_name = Column(String(100), nullable=False)
    weight = Column(String(20), nullable=False)
    price = Column(Float, nullable=False)
    quantity = Column(Integer, nullable=False)
    factory_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    rejected_at = Column(DateTime, default=datetime.utcnow)

class FactoryProduct(Base):
    __tablename__ = "factory_products"

    id = Column(Integer, primary_key=True, index=True)
    factory_id = Column(Integer, ForeignKey("users.id"))
    name = Column(String(100), nullable=False)
    category = Column(String(100), nullable=False)
    weight = Column(String(50), nullable=False)
    price = Column(Float, nullable=False)
    quantity = Column(Integer, nullable=False)

    factory = relationship("User", foreign_keys=[factory_id])
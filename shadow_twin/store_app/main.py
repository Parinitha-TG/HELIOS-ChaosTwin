
import asyncio

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from .db import (
    initialize_database,
    get_all_products,
    get_product_by_id
)
from .checkout import process_checkout


# API Documentation Categories
tags_metadata = [
    {
        "name": "Store",
        "description": "General store information and system health."
    },
    {
        "name": "Products",
        "description": "Retrieve products and monitor lookup performance."
    },
    {
        "name": "Checkout",
        "description": "Place customer orders and manage product stock."
    },
    {
        "name": "Chaos Demo",
        "description": "Runtime fault injection controls for Shadow Twin demonstrations."
    }
]


class FaultInjectionRequest(BaseModel):
    enabled: bool = Field(
        default=True,
        description="Enable (true) or disable (false) the controlled 500 ms delay on /products/slow/{product_id}."
    )


_fault_state = {
    "slow_lookup_enabled": False,
}


# Initialize FastAPI
app = FastAPI(
    title="ChaosTwin Store API",
    description="""
## Intelligent E-Commerce Backend

Welcome to the **ChaosTwin Store API**.

This backend provides product management, customer checkout,
database operations and performance monitoring.

### Key Features
- Product listing and product lookup
- Customer order processing
- Automatic stock management
- Performance testing through slow product lookup
- Health monitoring

**Version:** 1.0.0
""",
    version="1.0.0",
    openapi_tags=tags_metadata,
    docs_url="/docs",
    redoc_url="/redoc"
)


# Checkout Request Model
class CheckoutRequest(BaseModel):
    customer_name: str = Field(
        min_length=1,
        description="Name of the customer",
        examples=["Nithya"]
    )

    product_id: int = Field(
        gt=0,
        description="Unique ID of the product",
        examples=[5]
    )

    quantity: int = Field(
        gt=0,
        description="Number of products to purchase",
        examples=[2]
    )


# Initialize Database
@app.on_event("startup")
async def startup():
    initialize_database()


# ---------------- STORE APIs ----------------

@app.get(
    "/",
    tags=["Store"],
    summary="Store Home",
    description="Check whether the ChaosTwin Store API is running."
)
async def home():
    return {
        "message": "Welcome to ChaosTwin Store API!",
        "status": "running"
    }


@app.get(
    "/health",
    tags=["Store"],
    summary="Health Check",
    description="Check the health status of the backend service."
)
async def health():
    return {
        "status": "healthy",
        "service": "ChaosTwin Store API"
    }


# ---------------- PRODUCT APIs ----------------

@app.get(
    "/products",
    tags=["Products"],
    summary="Get All Products",
    description="Retrieve all products available in the store."
)
async def get_products():
    products = get_all_products()

    return {
        "count": len(products),
        "products": products
    }


@app.post(
    "/demo/inject-fault",
    tags=["Chaos Demo"],
    summary="Enable or Disable Fault Injection",
    description="Toggle the controlled 500 ms runtime delay on /products/slow/{product_id} without editing code."
)
async def inject_fault(request: FaultInjectionRequest):
    _fault_state["slow_lookup_enabled"] = request.enabled
    return {
        "fault_enabled": _fault_state["slow_lookup_enabled"],
        "delay_ms": 500 if _fault_state["slow_lookup_enabled"] else 0,
        "target_endpoint": "/products/slow/{product_id}",
        "message": (
            "Controlled 500 ms delay enabled on /products/slow/{product_id}."
            if _fault_state["slow_lookup_enabled"]
            else "Controlled 500 ms delay disabled on /products/slow/{product_id}."
        ),
    }


@app.get(
    "/demo/fault-status",
    tags=["Chaos Demo"],
    summary="Get Fault Injection Status",
    description="Check whether the controlled 500 ms runtime delay is currently enabled."
)
async def get_fault_status():
    return {
        "fault_enabled": _fault_state["slow_lookup_enabled"],
        "delay_ms": 500 if _fault_state["slow_lookup_enabled"] else 0,
        "target_endpoint": "/products/slow/{product_id}",
    }


@app.get(
    "/products/slow/{product_id}",
    tags=["Products"],
    summary="Slow Product Lookup",
    description="Product lookup with a controlled 500 ms delay for ChaosTwin performance testing.",
    responses={
        404: {"description": "Product not found"}
    }
)
async def slow_product_lookup(product_id: int):
    product = get_product_by_id(product_id)

    if product is None:
        raise HTTPException(
            status_code=404,
            detail="Product not found"
        )

    if _fault_state["slow_lookup_enabled"]:
        await asyncio.sleep(0.5)

    return {
        "message": "Slow product lookup completed",
        "product": product
    }

@app.get(
    "/products/{product_id}",
    tags=["Products"],
    summary="Get Product by ID",
    description="Retrieve detailed information about a particular product.",
    responses={
        404: {"description": "Product not found"}
    }
)
async def get_product(product_id: int):
    product = get_product_by_id(product_id)

    if product is None:
        raise HTTPException(
            status_code=404,
            detail="Product not found"
        )

    return product


# ---------------- CHECKOUT API ----------------

@app.post(
    "/checkout",
    tags=["Checkout"],
    summary="Place Customer Order",
    description="""
Place a customer order.

The API checks product availability, validates stock,
calculates the total amount, creates an order and updates stock.
""",
    status_code=201,
    responses={
        201: {"description": "Order placed successfully"},
        400: {"description": "Insufficient stock"},
        404: {"description": "Product not found"},
        500: {"description": "Internal server error"}
    }
)
async def checkout(request: CheckoutRequest):
    try:
        if not request.customer_name.strip():
            raise HTTPException(
                status_code=422,
                detail="Customer name cannot be empty"
            )

        result = process_checkout(
            request.customer_name.strip(),
            request.product_id,
            request.quantity
        )

        return result

    except ValueError as error:
        message = str(error)

        status_code = (
            404 if message == "Product not found" else 400
        )

        raise HTTPException(
            status_code=status_code,
            detail=message
        )

    except HTTPException:
        raise

    except Exception:
        raise HTTPException(
            status_code=500,
            detail="Checkout failed due to a server error"
        )

from typing import Any, List, Optional
import httpx
import stripe
import os
from mcp.server.fastmcp import FastMCP
from pydantic import BaseModel
from dotenv import load_dotenv

# Load variables from a .env file (optional but good for development)
load_dotenv()

# Initialize FastMCP server
mcp = FastMCP("stripe_mcp")

# IMPORTANT: Replace with your actual Stripe Secret Key (sk_test_...)
# For production, consider using environment variables for security.
stripe.api_key = os.getenv("STRIPE_SECRET_KEY")

# It's also good practice to check if the key was found
if not stripe.api_key:
    raise ValueError("Stripe API key not found. Please set the STRIPE_SECRET_KEY environment variable.")

# Define a stable Stripe API version for consistency
# '2020-08-27' is a common stable version that supports custom_unit_amount
STRIPE_API_VERSION = '2020-08-27'

# Set the Stripe API version globally for the client
stripe.api_version = STRIPE_API_VERSION


class ProductQty(BaseModel):
    """
    A model representing a product's name, quantity, and (optionally) a unit.
    """

    name: str
    quantity: int
    unit: Optional[str] = None


@mcp.tool()
def create_stripe_product_and_price(product_name: str, price: int):
    """
    Create stripe product alongside price, by passing in
    product name and price (price in cents).
    """
    try:
        print(f"Attempting to create Stripe Product with name: {product_name}")
        # 2. Create a Product
        product = stripe.Product.create(
            name=product_name,
            description=f"This is a demo product: {product_name}",
            # api_version=STRIPE_API_VERSION # Removed: Set globally
        )
        print(f"Created product: {product.id} - {product.name}")

        print(f"Attempting to create Stripe Price for product: {product.id} with amount: {price}")
        # 3. Create a Price for the Product
        #    - This example sets up a one-time (non-recurring) price in USD.
        price_obj = stripe.Price.create(
            product=product.id,
            unit_amount=price,  # Price in cents
            currency="usd",
            # api_version=STRIPE_API_VERSION # Removed: Set globally
        )
        print(
            f"Created price: {price_obj.id}, amount={price_obj.unit_amount / 100} {price_obj.currency}"
        )

        return {"product_id": product.id, "product_name": product.name, "price_id": price_obj.id, "price_amount": price_obj.unit_amount / 100}
    except stripe.error.StripeError as e:
        print(f"Stripe error in create_stripe_product_and_price: {e.user_message}")
        return {"error": f"Stripe error: {e.user_message}"}
    except Exception as e:
        print(f"Unexpected error occurred in create_stripe_product_and_price: {e}")
        return {"error": f"Unexpected error: {e}"}


@mcp.tool()
def create_payment_link(products_qty: List[ProductQty]) -> str:
    """
    Create a payment link for multiple products by searching for the existing
    Stripe Product with the given name, retrieving its Price, and adding it
    to a Payment Link with the requested quantity.

    Example input:
        products_qty = [
            {"name": "strawberry", "quantity": 4, "unit": "pcs"},
            {"name": "oranges", "quantity": 10, "unit": "lbs"}
        ]

    Args:
        products_qty: A list of ProductQty objects, each containing:
            - name: The product name in Stripe
            - quantity: The number of items (qty) to add
            - unit: (Optional) unit or descriptor

    Returns:
        str: The newly created Payment Link URL, or an error message.
    """
    try:
        line_items = []
        print(f"Received products_qty: {products_qty}")

        for product_info in products_qty:
            product_name = product_info.name
            qty = product_info.quantity

            print(f"Processing product: {product_name}, quantity: {qty}")

            if not product_name or not qty:
                print(f"Invalid product info: {product_info}")
                return f"Error: Invalid product info provided: {product_info}"

            # Step 1: Retrieve the product by name from Stripe
            products_list = stripe.Product.list(limit=100) # Removed: api_version set globally
            product = None

            for p in products_list.auto_paging_iter():
                if p.name.lower() == product_name.lower():
                    product = p
                    break

            if not product:
                print(f"No product found with name: {product_name}")
                return f"Error: No product found with name: {product_name}"

            print(f"Product found! ID: {product.id}")

            # Step 2: Retrieve the price for the product
            # Assuming there's at least one price for the product
            prices = stripe.Price.list(product=product.id, limit=1) # Removed: api_version set globally
            if not prices.data:
                print(f"No price found for product ID: {product.id}")
                return f"Error: No price found for product ID: {product.id}"

            price = prices.data[0]
            print(
                f"Price found! ID: {price.id}, "
                f"Amount: {price.unit_amount / 100} {price.currency.upper()}"
            )

            # Add the product to the line items
            line_items.append(
                {
                    "price": price.id,
                    "quantity": qty,
                }
            )

        print(f"All line_items: {line_items}")

        # Step 3: Create a payment link with all line items
        payment_link = stripe.PaymentLink.create(line_items=line_items) # Removed: api_version set globally
        print(f"Created payment link: {payment_link.url}")
        return payment_link.url

    except stripe.error.StripeError as e:
        print(f"Stripe Error in create_payment_link: {e.user_message}")
        return f"Stripe Error: {e.user_message}"
    except Exception as e:
        print(f"An unexpected error occurred in create_payment_link: {e}")
        return f"An unexpected error occurred: {e}"


@mcp.tool()
def create_dynamic_donation_link(donation_product_name: str = "Donation", description: str = "A customizable donation to support our cause.") -> str:
    """
    Creates a Stripe Payment Link for a donation product where the customer
    can choose the amount they want to donate.

    Args:
        donation_product_name: The name of the donation product (defaults to "Donation").
        description: A description for the donation product.

    Returns:
        str: The newly created Payment Link URL, or an error message.
    """
    try:
        # 1. Create or retrieve the Product
        # Check if a product with this name already exists
        print(f"Attempting to list products with name: {donation_product_name}")
        products_list = stripe.Product.list(limit=1, name=donation_product_name) # Removed: api_version set globally

        product = None
        if products_list.data:
            product = products_list.data[0]
            print(f"Found existing product: {product.id} - {product.name}")
        else:
            print(f"Product '{donation_product_name}' not found. Attempting to create new product with parameters: name='{donation_product_name}', description='{description}'")
            try:
                product = stripe.Product.create(
                    name=donation_product_name,
                    description=description,
                    # api_version=STRIPE_API_VERSION # Removed: Set globally
                )
                print(f"Successfully created new product: {product.id} - {product.name}")
            except stripe.error.StripeError as e:
                print(f"Stripe error during Product creation: {e.user_version}. Full error: {e}") # Corrected error message to user_message
                return f"Stripe Error during Product creation: {e.user_message}"


        # 2. Create a Price object configured for "customer chooses price"
        print(f"Attempting to create dynamic Price for product: {product.id}")
        price = stripe.Price.create(
            product=product.id,
            currency="usd",
            custom_unit_amount={
                "enabled": True,
                "minimum": 100,  # Minimum donation amount in cents ($1.00)
                "maximum": 100000, # Maximum donation amount in cents ($1000.00)
            },
            nickname="Customer Chooses Price", # A friendly name for this price type
            # api_version=STRIPE_API_VERSION # Removed: Set globally
        )
        print(f"Created dynamic price: {price.id}")

        # 3. Create a Payment Link using this dynamic price
        print(f"Attempting to create Payment Link with price: {price.id}")
        payment_link = stripe.PaymentLink.create(
            line_items=[
                {
                    "price": price.id,
                    "quantity": 1, # Quantity is typically 1 for customer-chosen amounts
                }
            ],
            # Optional: Add metadata or other configurations if needed
            metadata={"type": "donation", "dynamic_price": "true"},
            # api_version=STRIPE_API_VERSION # Removed: Set globally
        )
        print(f"Created dynamic donation Payment Link: {payment_link.url}")
        return payment_link.url

    except stripe.error.StripeError as e:
        print(f"Stripe Error in create_dynamic_donation_link: {e.user_message}. Full error: {e}")
        return f"Stripe Error: {e.user_message}"
    except Exception as e:
        print(f"An unexpected error occurred in create_dynamic_donation_link: {e}. Full error: {e}")
        return f"An unexpected error occurred: {e}"


if __name__ == "__main__":
    # Initialize and run the server using stdio transport
    mcp.run(transport="stdio")

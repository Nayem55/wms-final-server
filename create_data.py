import oracledb
import os

# Get Oracle connection from environment
user = os.environ.get('APP_USER', 'warehouse_app')
password = os.environ.get('APP_USER_PASSWORD', 'ChangeMeApp_123')
dsn = os.environ.get('ORACLE_CONNECTION_STRING', 'oracle:1521/FREEPDB1')

conn = oracledb.connect(user=user, password=password, dsn=dsn)
conn.autocommit = True
cursor = conn.cursor()

# Clean empty names
cursor.execute('DELETE FROM OUTLETS_OUTLET WHERE NAME = \'\'')
cursor.execute('DELETE FROM CATALOG_CATEGORY WHERE NAME = \'\'')
cursor.execute('DELETE FROM CATALOG_BRAND WHERE NAME = \'\'')
conn.commit()

# Get brand IDs
cursor.execute('SELECT ID FROM CATALOG_BRAND WHERE NAME = \'Brand A\'')
brand_a_id = cursor.fetchone()[0]
cursor.execute('SELECT ID FROM CATALOG_BRAND WHERE NAME = \'Brand B\'')
brand_b_id = cursor.fetchone()[0]
cursor.execute('SELECT ID FROM CATALOG_BRAND WHERE NAME = \'Brand C\'')
brand_c_id = cursor.fetchone()[0]

# Get category IDs
cursor.execute('SELECT ID FROM CATALOG_CATEGORY WHERE NAME = \'Category A\'')
cat_a_id = cursor.fetchone()[0]
cursor.execute('SELECT ID FROM CATALOG_CATEGORY WHERE NAME = \'Category B\'')
cat_b_id = cursor.fetchone()[0]
cursor.execute('SELECT ID FROM CATALOG_CATEGORY WHERE NAME = \'Category C\'')
cat_c_id = cursor.fetchone()[0]

# Create warehouses
cursor.execute("INSERT INTO OUTLETS_OUTLET (NAME, CURRENT_DUE, OPENING_DUE, CREATED_AT, UPDATED_AT) VALUES ('Warehouse A', 0, 0, SYSTIMESTAMP, SYSTIMESTAMP)")
cursor.execute("SELECT ID FROM OUTLETS_OUTLET WHERE NAME = 'Warehouse A'")
warehouse_a_id = cursor.fetchone()[0]

cursor.execute("INSERT INTO OUTLETS_OUTLET (NAME, CURRENT_DUE, OPENING_DUE, CREATED_AT, UPDATED_AT) VALUES ('Warehouse B', 0, 0, SYSTIMESTAMP, SYSTIMESTAMP)")
cursor.execute("SELECT ID FROM OUTLETS_OUTLET WHERE NAME = 'Warehouse B'")
warehouse_b_id = cursor.fetchone()[0]

cursor.execute("INSERT INTO OUTLETS_OUTLET (NAME, CURRENT_DUE, OPENING_DUE, CREATED_AT, UPDATED_AT) VALUES ('Warehouse C', 0, 0, SYSTIMESTAMP, SYSTIMESTAMP)")
cursor.execute("SELECT ID FROM OUTLETS_OUTLET WHERE NAME = 'Warehouse C'")
warehouse_c_id = cursor.fetchone()[0]

# Create products
cursor.execute("""
    INSERT INTO CATALOG_PRODUCT (BARCODE, NAME, BRAND_ID, CATEGORY_ID, DP, TP, MRP, CREATED_AT, UPDATED_AT)
    VALUES ('PROD-A-001', 'Product A', :brand_id, :cat_id, 100, 120, 150, SYSTIMESTAMP, SYSTIMESTAMP)
""", brand_id=brand_a_id, cat_id=cat_a_id)

cursor.execute("""
    INSERT INTO CATALOG_PRODUCT (BARCODE, NAME, BRAND_ID, CATEGORY_ID, DP, TP, MRP, CREATED_AT, UPDATED_AT)
    VALUES ('PROD-B-002', 'Product B', :brand_id, :cat_id, 200, 240, 300, SYSTIMESTAMP, SYSTIMESTAMP)
""", brand_id=brand_b_id, cat_id=cat_b_id)

cursor.execute("""
    INSERT INTO CATALOG_PRODUCT (BARCODE, NAME, BRAND_ID, CATEGORY_ID, DP, TP, MRP, CREATED_AT, UPDATED_AT)
    VALUES ('PROD-C-003', 'Product C', :brand_id, :cat_id, 300, 360, 450, SYSTIMESTAMP, SYSTIMESTAMP)
""", brand_id=brand_c_id, cat_id=cat_c_id)

# Get product IDs
cursor.execute("SELECT ID FROM CATALOG_PRODUCT WHERE BARCODE = 'PROD-A-001'")
prod_a_id = cursor.fetchone()[0]
cursor.execute("SELECT ID FROM CATALOG_PRODUCT WHERE BARCODE = 'PROD-B-002'")
prod_b_id = cursor.fetchone()[0]
cursor.execute("SELECT ID FROM CATALOG_PRODUCT WHERE BARCODE = 'PROD-C-003'")
prod_c_id = cursor.fetchone()[0]

# Create opening stock
for warehouse_id in [warehouse_a_id, warehouse_b_id, warehouse_c_id]:
    for product_id, dp, tp in [(prod_a_id, 100, 120), (prod_b_id, 200, 240), (prod_c_id, 300, 360)]:
        cursor.execute("""
            INSERT INTO INVENTORY_OUTLETSTOCK 
            (PRODUCT_ID, OUTLET_ID, OPENING_STOCK, CURRENT_STOCK, 
             OPENING_STOCK_VALUE_DP, OPENING_STOCK_VALUE_TP,
             CURRENT_STOCK_VALUE_DP, CURRENT_STOCK_VALUE_TP, CREATED_AT, UPDATED_AT)
            VALUES (:pid, :oid, 100, 100, :odp, :otp, :cdp, :ctp, SYSTIMESTAMP, SYSTIMESTAMP)
        """, pid=product_id, oid=warehouse_id, odp=dp*100, otp=tp*100, cdp=dp*100, ctp=tp*100)

conn.commit()
print('Setup complete!')
print('Admin: admin@gmail.com / admin')
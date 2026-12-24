# src/rhosocial/user/ddl/__init__.py
"""This library's schema as data definition: named queries and named migrations.

``queries`` turns the registered models into the selected backend's typed DDL
statements; ``migrations`` orders those statements into versions a backend CLI
can apply.  Both are backend-level surfaces: the dialect decides the SQL, this
package decides the schema.
"""

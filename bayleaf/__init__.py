"""Make PyMySQL present itself as MySQLdb, so Django's `django.db.backends.mysql`
engine (which imports the MySQLdb module) works with PyMySQL installed instead.
PyMySQL is pure Python, so it needs no C compiler or MySQL client headers to
install — simpler than mysqlclient for a typical student setup. If you install
mysqlclient instead, delete the two lines below; Django will then import the
real MySQLdb (mysqlclient) directly, and this shim is not needed.
"""
import pymysql

pymysql.install_as_MySQLdb()

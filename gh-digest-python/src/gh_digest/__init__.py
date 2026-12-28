"""Reads your GitHub notifications, sorts them with fixed rules and a local
model, and emails you what needs attention.

Rules decide what is included. The model only ranks and summarizes, and it has
no tools. It can never hide a mention, an assignment, a review request, or a
reply on a thread you opened.
"""

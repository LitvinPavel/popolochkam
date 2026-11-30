{{
    "revision": "{{ revision }}",
    "down_revision": "{{ down_revision }}",
    "branch_labels": {{ branch_labels }},
    "depends_on": {{ depends_on }}
}}

"""{{ message }}"""

{{ imports }}

{{ upgrade_op }}

{{ downgrade_op }}

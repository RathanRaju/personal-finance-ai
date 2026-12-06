select
    category,
    category_group,
    is_spending,
    is_essential,
    description
from {{ ref('categories') }}

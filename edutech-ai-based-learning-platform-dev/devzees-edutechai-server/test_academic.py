import asyncio
from services.academic_client import AcademicClient

async def test():
    client = AcademicClient()
    for q in ['Linked Lists', 'What is a linked list?', 'How do transformers work']:
        papers = await client.search_all(q, max_results=3)
        print(f'"{q}" -> {len(papers)} papers')

asyncio.run(test())

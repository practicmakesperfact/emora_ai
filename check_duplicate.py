import asyncio
from sqlalchemy import select, text
from app.database.connection import AsyncSessionLocal
from app.models.conversation import Message

async def check_messages():
    async with AsyncSessionLocal() as db:
        # Find recent conversation with at least 3 messages
        result = await db.execute(
            text('''
                SELECT conversation_id, COUNT(*) as msg_count
                FROM messages
                GROUP BY conversation_id
                HAVING COUNT(*) >= 3
                ORDER BY MAX(created_at) DESC
                LIMIT 1
            ''')
        )
        conv = result.fetchone()
        if not conv:
            print('No conversation with 3+ messages found')
            return
        
        conv_id = conv[0]
        print(f'Conversation ID: {conv_id}')
        print('=' * 100)
        
        # Get last 6 messages
        result = await db.execute(
            select(Message)
            .where(Message.conversation_id == conv_id)
            .order_by(Message.created_at.desc())
            .limit(6)
        )
        messages = list(result.scalars().all())
        messages.reverse()
        
        for msg in messages:
            content_preview = msg.content[:80].replace('\n', ' ')
            citations = 'None' if msg.source_citations is None else str(msg.source_citations)[:50]
            print(f'ID: {msg.id:3} | Role: {msg.role:9} | Time: {msg.created_at}')
            print(f'Citations: {citations}')
            print(f'Content: {content_preview}')
            print('-' * 100)
        
        # Check for duplicate assistant messages
        assistant_msgs = [m for m in messages if m.role == 'assistant']
        if len(assistant_msgs) >= 2:
            if assistant_msgs[-1].content == assistant_msgs[-2].content:
                print('\n!!! DUPLICATE FOUND IN DATABASE !!!')
                print(f'Messages {assistant_msgs[-2].id} and {assistant_msgs[-1].id} are identical')
            else:
                print('\n✓ Assistant messages are different in database')

asyncio.run(check_messages())

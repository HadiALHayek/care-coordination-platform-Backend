"""
WebSocket Consumers for Real-Time Chat

This module implements WebSocket consumers for real-time chat messaging.
It handles WebSocket connections, message sending/receiving, and broadcasting
to connected users.
"""

import json
import logging
from channels.generic.websocket import AsyncWebsocketConsumer
from channels.db import database_sync_to_async
from django.contrib.auth import get_user_model
from django.db.models import Q
from .models import ChatMessage, PatientDoctorRelationship, AuditLog
from admin_panel.views import get_patient

logger = logging.getLogger(__name__)
User = get_user_model()


class ChatConsumer(AsyncWebsocketConsumer):
    """
    WebSocket consumer for real-time chat messaging.
    
    Handles:
    - WebSocket connection/disconnection
    - Sending and receiving messages
    - Broadcasting messages to recipient
    - Permission checking
    - Audit logging
    
    URL Pattern: ws://host/ws/chat/{user_id}/
    Query Parameter: ?token=your_auth_token
    """

    async def connect(self):
        """
        Handle WebSocket connection.
        
        Authenticates user, validates chat permissions, and joins user to
        a room group for message broadcasting.
        """
        # Get user from scope (set by TokenAuthMiddleware)
        self.user = self.scope.get('user')
        
        # Check if user is authenticated
        if not self.user:
            await self.close(code=4001)  # Unauthorized
            return
        
        # Get recipient user ID from URL
        self.recipient_id = int(self.scope['url_route']['kwargs']['user_id'])
        
        # Validate recipient exists and can chat
        recipient = await self.get_user(self.recipient_id)
        if not recipient:
            await self.close(code=4004)  # Not Found
            return
        
        # Check if users can chat (permission check)
        can_chat = await self.check_chat_permission(self.user, recipient)
        if not can_chat:
            await self.close(code=4003)  # Forbidden
            return
        
        # Store recipient for later use
        self.recipient = recipient
        
        # Create room name for this conversation
        # Use sorted IDs to ensure same room for both users
        user_ids = sorted([self.user.id, self.recipient_id])
        self.room_group_name = f'chat_{user_ids[0]}_{user_ids[1]}'
        
        # Join room group
        await self.channel_layer.group_add(
            self.room_group_name,
            self.channel_name
        )
        
        # Accept WebSocket connection
        await self.accept()
        
        logger.info(f"WebSocket connected: User {self.user.id} -> User {self.recipient_id}")
        
        # Send connection confirmation
        await self.send(text_data=json.dumps({
            'type': 'connection_established',
            'message': 'Connected to chat',
            'recipient_id': self.recipient_id,
            'recipient_name': recipient.full_name,
        }))
    
    async def disconnect(self, close_code):
        """
        Handle WebSocket disconnection.
        
        Removes user from room group when connection closes.
        """
        if hasattr(self, 'room_group_name'):
            # Leave room group
            await self.channel_layer.group_discard(
                self.room_group_name,
                self.channel_name
            )
        
        logger.info(f"WebSocket disconnected: User {self.user.id}, code: {close_code}")
    
    async def receive(self, text_data):
        """
        Handle message received from WebSocket.
        
        Processes incoming messages, saves to database, and broadcasts
        to recipient.
        
        Expected JSON format:
        {
            "message": "Hello, doctor!",
            "type": "chat_message"  // optional
        }
        """
        try:
            data = json.loads(text_data)
            message_text = data.get('message', '').strip()
            
            if not message_text:
                await self.send(text_data=json.dumps({
                    'type': 'error',
                    'message': 'Message cannot be empty'
                }))
                return
            
            # Save message to database
            chat_message = await self.save_message(
                sender=self.user,
                recipient=self.recipient,
                message=message_text
            )
            
            # Log access for audit trail
            await self.log_chat_access(chat_message)
            
            # Broadcast message to room group (both sender and recipient receive it)
            await self.channel_layer.group_send(
                self.room_group_name,
                {
                    'type': 'chat_message',
                    'message_id': chat_message.id,
                    'sender_id': self.user.id,
                    'sender_name': self.user.full_name,
                    'recipient_id': self.recipient_id,
                    'recipient_name': self.recipient.full_name,
                    'message': message_text,
                    'timestamp': chat_message.timestamp.isoformat(),
                }
            )
            
        except json.JSONDecodeError:
            await self.send(text_data=json.dumps({
                'type': 'error',
                'message': 'Invalid JSON format'
            }))
        except Exception as e:
            logger.error(f"Error processing message: {str(e)}")
            await self.send(text_data=json.dumps({
                'type': 'error',
                'message': 'An error occurred while processing your message'
            }))
    
    async def chat_message(self, event):
        """
        Handle chat message event from room group.
        
        Sends message to WebSocket when received from group.
        This is called when a message is broadcast to the room.
        """
        # Send message to WebSocket
        await self.send(text_data=json.dumps({
            'type': 'chat_message',
            'message_id': event['message_id'],
            'sender_id': event['sender_id'],
            'sender_name': event['sender_name'],
            'recipient_id': event['recipient_id'],
            'recipient_name': event['recipient_name'],
            'message': event['message'],
            'timestamp': event['timestamp'],
        }))
    
    # Database operations (async wrappers)
    
    @database_sync_to_async
    def get_user(self, user_id):
        """Get user by ID."""
        try:
            return User.objects.get(id=user_id)
        except User.DoesNotExist:
            return None
    
    @database_sync_to_async
    def check_chat_permission(self, user1, user2):
        is_doctor_1 = hasattr(user1, "doctor_profile")
        is_doctor_2 = hasattr(user2, "doctor_profile")

        if is_doctor_1 and not is_doctor_2:
            doctor, patient = user1, user2
        elif is_doctor_2 and not is_doctor_1:
            doctor, patient = user2, user1
        else:
            return False

        return PatientDoctorRelationship.objects.filter(
            doctor=doctor,
            patient=patient,
            status="ACTIVE",
        ).exists()


    
    @database_sync_to_async
    def save_message(self, sender, recipient, message):
        """
        Save chat message to database.
        
        Returns:
            ChatMessage instance
        """
        return ChatMessage.objects.create(
            sender=sender,
            recipient=recipient,
            message=message,
        )
    
    @database_sync_to_async
    def log_chat_access(self, chat_message):
        """
        Log chat access for audit trail.
        
        Uses the same logic as log_access() from views.py.
        """
        try:
            # Determine which user is the patient
            patient_obj = None
            if hasattr(chat_message.sender, "patient_profile"):
                patient_obj = chat_message.sender
            elif hasattr(chat_message.recipient, "patient_profile"):
                patient_obj = chat_message.recipient
            
            if patient_obj:
                AuditLog.objects.create(
                    actor=chat_message.sender,
                    patient=patient_obj,
                    action="SEND_CHAT",
                    metadata={"message_id": chat_message.id, "via": "websocket"},
                )
        except Exception as e:
            logger.error(f"Error logging chat access: {str(e)}")


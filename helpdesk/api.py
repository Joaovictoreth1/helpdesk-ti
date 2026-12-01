from django.db import transaction
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from .access import is_manager, operators, visible_tickets, works_queue
from .models import Comment, Ticket
from .views import register_response


class TicketSerializer(serializers.ModelSerializer):
    assignee = serializers.PrimaryKeyRelatedField(queryset=operators(), allow_null=True, required=False)

    class Meta:
        model = Ticket
        fields = ("id", "title", "description", "sector", "category", "priority", "status",
                  "requester", "assignee", "created_at", "updated_at", "resolved_at", "response_deadline",
                  "first_response_at", "sla_deadline")
        read_only_fields = ("id", "requester", "created_at", "updated_at", "resolved_at",
                            "response_deadline", "first_response_at", "sla_deadline")


class CommentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Comment
        fields = ("id", "author", "body", "internal", "created_at")
        read_only_fields = ("id", "author", "created_at")


class StatusSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=Ticket.Status.choices)


class TicketViewSet(viewsets.ModelViewSet):
    serializer_class = TicketSerializer
    queryset = Ticket.objects.none()

    def get_queryset(self):
        return visible_tickets(self.request.user)

    def perform_create(self, serializer):
        actor = self.request.user
        if not works_queue(actor) and {"status", "assignee"} & serializer.validated_data.keys():
            raise PermissionDenied("Somente a equipe pode atribuir ou escolher o status do chamado.")
        ticket = Ticket(**serializer.validated_data, requester=actor)
        ticket.save(actor=actor)
        serializer.instance = ticket

    def perform_update(self, serializer):
        actor = self.request.user
        if not works_queue(actor):
            raise PermissionDenied
        ticket = serializer.instance
        for name, value in serializer.validated_data.items():
            setattr(ticket, name, value)
        if serializer.validated_data:
            ticket.save(actor=actor, update_fields=serializer.validated_data.keys())

    def perform_destroy(self, instance):
        if not is_manager(self.request.user):
            raise PermissionDenied
        instance.archived_at = timezone.now()
        instance.save(actor=self.request.user, update_fields=["archived_at"])

    @extend_schema(methods=["GET"], responses=CommentSerializer(many=True))
    @extend_schema(methods=["POST"], request=CommentSerializer, responses={201: CommentSerializer})
    @action(detail=True, methods=["get", "post"])
    def comments(self, request, pk=None):
        ticket = self.get_object()
        operator = works_queue(request.user)
        if request.method == "GET":
            comments = ticket.comments.all() if operator else ticket.comments.filter(internal=False)
            page = self.paginate_queryset(comments)
            return self.get_paginated_response(CommentSerializer(page, many=True).data)
        form = CommentSerializer(data=request.data)
        form.is_valid(raise_exception=True)
        if form.validated_data.get("internal") and not operator:
            raise PermissionDenied
        with transaction.atomic():
            comment = form.save(ticket=ticket, author=request.user)
            if operator and not comment.internal:
                register_response(ticket, request.user, comment.created_at)
        return Response(form.data, status=201)

    @extend_schema(request=StatusSerializer, responses=TicketSerializer)
    @action(detail=True, methods=["patch"], url_path="status")
    def change_status(self, request, pk=None):
        ticket = self.get_object()
        if not works_queue(request.user):
            raise PermissionDenied
        form = StatusSerializer(data=request.data)
        form.is_valid(raise_exception=True)
        ticket.status = form.validated_data["status"]
        ticket.save(actor=request.user, update_fields=["status"])
        return Response(TicketSerializer(ticket).data)

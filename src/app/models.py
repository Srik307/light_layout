import uuid
from datetime import datetime, timezone

from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import UniqueConstraint, func


db = SQLAlchemy()


class Agent(db.Model):
    __tablename__ = "agents"

    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    name = db.Column(db.Text, nullable=False)
    username = db.Column(db.Text, nullable=False, unique=True, index=True)
    password_hash = db.Column(db.Text, nullable=False)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    clients = db.relationship("Client", back_populates="agent", cascade="all, delete-orphan")

    def to_dict(self):
        return {"id": self.id, "name": self.name, "username": self.username, "is_active": self.is_active}


class Client(db.Model):
    __tablename__ = "clients"
    __table_args__ = (
        UniqueConstraint("agent_id", "internal_name", name="uq_client_agent_internal_name"),
        UniqueConstraint("encrypted_token", name="uq_client_encrypted_token"),
    )

    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    agent_id = db.Column(db.String(36), db.ForeignKey("agents.id", ondelete="CASCADE"), nullable=False, index=True)
    project_phase = db.Column(db.Text, nullable=False, index=True)
    internal_name = db.Column(db.Text, nullable=False)
    display_name = db.Column(db.Text, nullable=False)
    encrypted_token = db.Column(db.Text, nullable=False, unique=True, index=True)
    share_url = db.Column(db.Text, nullable=False)
    is_link_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    agent = db.relationship("Agent", back_populates="clients")
    wishlists = db.relationship("ClientWishlist", back_populates="client", cascade="all, delete-orphan")

    def to_dict(self, include_wishlist=False):
        data = {
            "id": self.id,
            "agent_id": self.agent_id,
            "project_phase": self.project_phase,
            "internal_name": self.internal_name,
            "display_name": self.display_name,
            "share_url": self.share_url,
            "is_link_active": self.is_link_active,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
        if include_wishlist:
            data["wishlist"] = [item.plot_no for item in self.wishlists]
        return data


class ClientWishlist(db.Model):
    __tablename__ = "client_wishlists"
    __table_args__ = (
        UniqueConstraint("client_id", "project_phase", "plot_no", name="uq_wishlist_client_phase_plot"),
    )

    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    client_id = db.Column(db.String(36), db.ForeignKey("clients.id", ondelete="CASCADE"), nullable=False, index=True)
    project_phase = db.Column(db.Text, nullable=False, index=True)
    plot_no = db.Column(db.Text, nullable=False, index=True)
    added_by = db.Column(db.Text, nullable=False, default="client")
    created_at = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    client = db.relationship("Client", back_populates="wishlists")

    def to_dict(self):
        return {
            "id": self.id,
            "client_id": self.client_id,
            "project_phase": self.project_phase,
            "plot_no": self.plot_no,
            "added_by": self.added_by,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class ProjectSheet(db.Model):
    __tablename__ = "project_sheets"

    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_phase = db.Column(db.Text, nullable=False, index=True)
    sheet_label = db.Column(db.Text, nullable=False)
    start_plot = db.Column(db.Text, nullable=False)
    end_plot = db.Column(db.Text, nullable=False)
    sheet_url = db.Column(db.Text, nullable=False)
    spreadsheet_id = db.Column(db.Text, nullable=False)
    gid = db.Column(db.Text, nullable=False, default="0")
    as_on_label = db.Column(db.Text)
    reported_vacant_count = db.Column(db.Integer)
    last_synced_at = db.Column(db.DateTime(timezone=True))
    sync_status = db.Column(db.Text, nullable=False, default="syncing")
    error_message = db.Column(db.Text)
    created_by = db.Column(db.String(36))
    created_at = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    inventory = db.relationship("PlotInventory", back_populates="source_sheet", cascade="all, delete-orphan")

    def to_dict(self):
        return {
            "id": self.id,
            "project_phase": self.project_phase,
            "sheet_label": self.sheet_label,
            "start_plot": self.start_plot,
            "end_plot": self.end_plot,
            "sheet_url": self.sheet_url,
            "spreadsheet_id": self.spreadsheet_id,
            "gid": self.gid,
            "as_on_label": self.as_on_label,
            "reported_vacant_count": self.reported_vacant_count,
            "last_synced_at": self.last_synced_at.isoformat() if self.last_synced_at else None,
            "sync_status": self.sync_status,
            "error_message": self.error_message,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class PlotInventory(db.Model):
    __tablename__ = "plot_inventory"
    __table_args__ = (UniqueConstraint("project_phase", "plot_no", name="uq_plot_inventory_phase_plot"),)

    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_phase = db.Column(db.Text, nullable=False, index=True)
    plot_no = db.Column(db.Text, nullable=False, index=True)
    sqft = db.Column(db.Numeric(12, 2))
    facing = db.Column(db.Text)
    status = db.Column(db.Text, nullable=False, default="Available")
    source_sheet_id = db.Column(db.String(36), db.ForeignKey("project_sheets.id", ondelete="CASCADE"), nullable=False)
    updated_at = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    source_sheet = db.relationship("ProjectSheet", back_populates="inventory")

    def to_dict(self):
        return {
            "id": self.id,
            "project_phase": self.project_phase,
            "plot_no": self.plot_no,
            "sqft": float(self.sqft) if self.sqft is not None else None,
            "facing": self.facing,
            "status": self.status,
            "source_sheet_id": self.source_sheet_id,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class LayoutLayer(db.Model):
    __tablename__ = "layout_layers"
    __table_args__ = (
        UniqueConstraint("project_phase", "layer_name", name="uq_layout_layers_phase_name"),
    )

    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_phase = db.Column(db.Text, nullable=False, index=True)
    layer_name = db.Column(db.Text, nullable=False, index=True)
    storage_bucket = db.Column(db.Text, nullable=False)
    storage_path = db.Column(db.Text, nullable=False)
    public_url = db.Column(db.Text, nullable=False)
    version = db.Column(db.Text, nullable=False, default="1")
    feature_count = db.Column(db.Integer, nullable=False, default=0)
    updated_at = db.Column(
        db.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    def versioned_url(self):
        base = str(self.public_url or "").strip()
        if not base:
            return ""
        if self.version:
            separator = "&" if "?" in base else "?"
            return f"{base}{separator}v={self.version}"
        return base

    def to_dict(self):
        return {
            "id": self.id,
            "project_phase": self.project_phase,
            "layer_name": self.layer_name,
            "storage_bucket": self.storage_bucket,
            "storage_path": self.storage_path,
            "public_url": self.public_url,
            "url": self.versioned_url(),
            "version": self.version,
            "feature_count": self.feature_count,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


package com.hushguard.android.data.local

import android.content.Context
import androidx.room.Dao
import androidx.room.Database
import androidx.room.Entity
import androidx.room.Insert
import androidx.room.OnConflictStrategy
import androidx.room.PrimaryKey
import androidx.room.Query
import androidx.room.Room
import androidx.room.RoomDatabase
import androidx.room.Upsert
import kotlinx.coroutines.flow.Flow
import net.zetetic.database.sqlcipher.SupportOpenHelperFactory

@Entity(tableName = "session_metadata")
data class SessionMetadataEntity(
    @PrimaryKey val key: Int = 1,
    val userId: String,
    val email: String,
    val displayName: String,
    val emailVerified: Boolean,
    val cachedAtEpochMs: Long,
)

@Entity(tableName = "trusted_contacts")
data class CachedContactEntity(
    @PrimaryKey val id: String,
    val displayName: String,
    val phoneNumberE164: String?,
    val email: String?,
    val relationship: String?,
    val notificationChannelsJson: String,
    val verifiedChannelsJson: String,
    val createdAt: String?,
)

@Entity(tableName = "emergency_history")
data class CachedEmergencyEntity(
    @PrimaryKey val id: String,
    val occurredAt: String,
    val status: String,
    val riskLevel: String,
    val classification: String,
    val riskScore: Float,
    val latitude: Double?,
    val longitude: Double?,
)

@Entity(tableName = "app_settings")
data class AppSettingEntity(@PrimaryKey val name: String, val value: String)

@Dao
interface LocalDao {
    @Query("SELECT * FROM session_metadata WHERE `key` = 1 LIMIT 1")
    suspend fun sessionMetadata(): SessionMetadataEntity?

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun saveSessionMetadata(value: SessionMetadataEntity)

    @Query("DELETE FROM session_metadata") suspend fun clearSessionMetadata()

    @Query("SELECT * FROM trusted_contacts ORDER BY createdAt DESC")
    fun observeContacts(): Flow<List<CachedContactEntity>>

    @Upsert suspend fun upsertContacts(values: List<CachedContactEntity>)
    @Query("DELETE FROM trusted_contacts WHERE id = :id") suspend fun deleteContact(id: String)
    @Query("DELETE FROM trusted_contacts") suspend fun clearContacts()

    @Query("SELECT * FROM emergency_history ORDER BY occurredAt DESC")
    fun observeEmergencies(): Flow<List<CachedEmergencyEntity>>

    @Upsert suspend fun upsertEmergencies(values: List<CachedEmergencyEntity>)
    @Query("DELETE FROM emergency_history WHERE id = :id") suspend fun deleteEmergency(id: String)
    @Query("DELETE FROM emergency_history") suspend fun clearEmergencies()

    @Query("SELECT value FROM app_settings WHERE name = :name LIMIT 1")
    suspend fun setting(name: String): String?

    @Upsert suspend fun saveSetting(value: AppSettingEntity)
}

@Database(
    entities = [SessionMetadataEntity::class, CachedContactEntity::class, CachedEmergencyEntity::class, AppSettingEntity::class],
    version = 1,
    exportSchema = true,
)
abstract class LocalDatabase : RoomDatabase() {
    abstract fun dao(): LocalDao

    companion object {
        fun open(context: Context, passphrase: ByteArray): LocalDatabase {
            System.loadLibrary("sqlcipher")
            return Room.databaseBuilder(context, LocalDatabase::class.java, "hushguard-secure.db")
                .openHelperFactory(SupportOpenHelperFactory(passphrase))
                .build()
        }
    }
}

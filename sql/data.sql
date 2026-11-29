-- Sample data for data_menders (run after schema.sql)
-- Run:  mysql -u root -p data_menders < sql/data.sql
-- Insert parent tables before child tables (users → organizer_profiles → venues …).
-- Accounts with real passwords are created with scripts/create_user.py, because
-- passwords must be stored hashed (NFR-01).

USE data_menders;
SET NAMES utf8mb4 COLLATE utf8mb4_unicode_ci;  -- Turkish characters load correctly whatever the client's default charset is

-- =====================================================================
-- Demir Demirtaş — users, organizer_profiles
-- =====================================================================
-- Extra users can be created with scripts/create_user.py (hashed passwords).
-- Demo password for every account below except #8: DemoPass123!  (fictional data only)
-- Hashes were made with werkzeug.security.generate_password_hash (scrypt, random salt).
-- user_id values are fixed so that other sections can reference them (see "Sample data ID plan" in README.md):
--   1 admin
--   3, 4, 9, 10 approved organizers: use only these as events.organizer_id and follows.organizer_id
--   2, 11–40 active attendees: use these for orders, tickets, follows and favorites
--   5 attendee with a pending organizer application · 6 attendee with a rejected application
--   7 deactivated · 8 deleted (anonymized): special cases, do not use them in other sections
INSERT INTO users (user_id, email, password_hash, full_name, role, is_active, created_at, deleted_at) VALUES
 (1, 'admin@example.com', 'scrypt:32768:8:1$WybkAMk5U179SXBm$f72d2059b22c4344ecceb50654f9bc69e149cc98f05aa8efa2bfd0b99e849fcf87ee1aaaadc9dc1104e3c607c971e34c8381d4ce155d688738ab444d0d6612c9', 'Selin Arslan', 'admin', TRUE, '2026-09-01 10:00:00', NULL),
 (2, 'ayse.yilmaz@example.com', 'scrypt:32768:8:1$026DFu9HgixfRyiq$d870c0a913f63ecfd4b083d9afe57a5985ea9671508e3dfc3fa29a651ea35899770a803b300f9969f2e310233ccc35b3ed3135ee461416d40c9d1a009aa0e187', 'Ayşe Yılmaz', 'attendee', TRUE, '2026-09-03 14:20:00', NULL),
 (3, 'mehmet.kaya@example.com', 'scrypt:32768:8:1$WCCkzUgOUNXXy0md$b16a410d7c9f9439d85f769b2c6d4f698759f4fc5cd8753806da9195be86f3d340c7455c87e2d856f326429ee39a4d6ca2c4f2c636e8b7277fe5323feaed5d7d', 'Mehmet Kaya', 'organizer', TRUE, '2026-09-04 09:15:00', NULL),
 (4, 'zeynep.demir@example.com', 'scrypt:32768:8:1$ujiIWNjMgg6iJeW7$4ce2c7099e574c6402804c5bda087c59ff4071bc1c1cadd6c492a91dc25e5b1d342e78b218f9ac35101135b8b1674f4d5299cb1048ae4d29f00d82fe106994e1', 'Zeynep Demir', 'organizer', TRUE, '2026-09-05 18:40:00', NULL),
 (5, 'can.ozturk@example.com', 'scrypt:32768:8:1$a2WWVDfwwPw1GGxj$70d40c367de1cfc51a9a34f1897a42cdb2885e54b89a03286f77bc2ef236f906b2951838cc71d97fafa6b4d56c7d58c6d5a7a43e85a64221073e7b417d27b2d9', 'Can Öztürk', 'attendee', TRUE, '2026-09-10 11:05:00', NULL),
 (6, 'elif.sahin@example.com', 'scrypt:32768:8:1$8vEIOlxr8AkEdPxM$eb05ef73c910331af89c31040b5a37ade95136d1931a0d4cd9626f2b628c64ffe500402ed956e9f06127d938500809dac9e5c415c6d59302496d5bdf6ac61be9', 'Elif Şahin', 'attendee', TRUE, '2026-09-12 16:30:00', NULL),
 (7, 'burak.celik@example.com', 'scrypt:32768:8:1$a4lZn8SK3h8CTgBd$e18db821aa792c433d1165f58f3790553129bfc60afcc5a45ea74c9623fb22d7589437681e0461b29a987d935f8ed6b152237e868644f8e51577f4dde8a52d29', 'Burak Çelik', 'attendee', FALSE, '2026-09-15 08:45:00', NULL),
 (8, 'deleted-8@deleted.invalid', 'scrypt:32768:8:1$L5pxe5DCx56L7pVj$296ea9c0ad05e783a3f29577afb51908bb591dbb45e42e8818451419851d7228f54d28651760c0a4e3c4cde0ff709ca2ce3d0c1942056322ec4e83664c9ae467', 'Deleted user', 'attendee', FALSE, '2026-09-20 13:00:00', '2026-10-25 21:10:00'),
 (9, 'deniz.aydin@example.com', 'scrypt:32768:8:1$iDxr4tUlNuUYLjiW$76f924dc42d9af9795dd6db429f50a866b4b475f64097a6ee0d9820de5f9c50803e9888328fdb55ff73f08a38d98bdb15b02a3110e02718d9f16aff423ef5240', 'Deniz Aydın', 'organizer', TRUE, '2026-09-23 16:34:00', NULL),
 (10, 'ece.koc@example.com', 'scrypt:32768:8:1$71M4VitkN81oKMIQ$79bbf1455bfbae48d0f87d0c2bed2d7aa556f532c75d7157a45cff28958cdef917e6ef93076275f78bb7e24d9772052f952d99842a871e7268d28d04e198ad19', 'Ece Koç', 'organizer', TRUE, '2026-09-26 00:00:00', NULL),
 (11, 'ahmet.yildiz@example.com', 'scrypt:32768:8:1$exkVqS02mqIiseIy$172543c3545e7c0a2a9a5339c9eb95c01caf443fb297e7a2839d7cd0a40f382da3cd85fd45137441607a4d43dc501dc7c284a5cf11d9ed3941293af35457be40', 'Ahmet Yıldız', 'attendee', TRUE, '2026-09-28 02:12:00', NULL),
 (12, 'merve.aksoy@example.com', 'scrypt:32768:8:1$jYrtRhWs6STvU00W$acdc5b6f9b879168566ec72cdbbe65b14f0ddb9c11d36633190a48a14816460e39378136e33360336d1ea44021e9bb0a3b6b01be2b31adc304f2b83c8934e50a', 'Merve Aksoy', 'attendee', TRUE, '2026-09-29 00:36:00', NULL),
 (13, 'emre.dogan@example.com', 'scrypt:32768:8:1$Sas5xBFOSguhqa6M$ba7d09ccb04c1f6a67b10b40245fac9a7b19ade1c2379a5c360d8810bc6df1cd4daf68081d19db53bd72ce24823b56850726d86896d287a9c576c2f609488a36', 'Emre Doğan', 'attendee', TRUE, '2026-09-30 21:48:00', NULL),
 (14, 'buse.kilic@example.com', 'scrypt:32768:8:1$dQCfcIe7uIp4zZIu$f333058833526eb4ca6ea313f23fd715b99995b82d4eca9ee83e8e5dd3fe493755b5104e451468b436e571c02dc0d4d7f4d37f0db730ff5a7818123b54372baf', 'Buse Kılıç', 'attendee', TRUE, '2026-10-03 02:37:00', NULL),
 (15, 'kaan.erdem@example.com', 'scrypt:32768:8:1$2Qq1LOCD7mNwdoFF$b14c0c7ce41193beb1083c904d516174d4237da145d1f14d0c69472c0eb659c5a69788db0e571786249d97a4882725c7b65ac45523fbce941ae0dab0e5816380', 'Kaan Erdem', 'attendee', TRUE, '2026-10-04 23:58:00', NULL),
 (16, 'i̇rem.polat@example.com', 'scrypt:32768:8:1$Cjv7Zms4l2yXOLQQ$4d3807815dcbcd07b7a30f59f31ad4980c757de6d0d8fd1089fc6dee96ffe34200a86a2e8045f89f2188a8ef1dadc1d7c5cc0eb13efbd6e34a7ca9e86a1bae31', 'İrem Polat', 'attendee', TRUE, '2026-10-06 03:40:00', NULL),
 (17, 'oguz.kurt@example.com', 'scrypt:32768:8:1$BHPJlhAROChgZZQb$97069fc871dc06c844b851d62959f9bd5da3ac7ff6d79cf561b413b1cddccf671dfb3c845c50424827ac4132d25529641e1aa6ff9eb7dfb192a84e65333e7813', 'Oğuz Kurt', 'attendee', TRUE, '2026-10-08 09:41:00', NULL),
 (18, 'selin.ozkan@example.com', 'scrypt:32768:8:1$u4b1hrqFwRsjGh27$ca9f74f08759b7967dac15ce1624bf0c33bd8869b08ac5e65f74425497c535197922eb5eabaf745022862118eac5adbf64b0a8a0405da4ef7bc4562b0fa33c4a', 'Selin Özkan', 'attendee', TRUE, '2026-10-10 21:55:00', NULL),
 (19, 'baris.ucar@example.com', 'scrypt:32768:8:1$HQeu3kXhbCETUGvs$c1488ef48c7ee1d1eb7af9f95d33ced7846f589cc306d92f2ca52ded81ee8247efffb00ca8c8e3ae7beb09f071d313d925171047e1364db1a2f0e1f364a5d559', 'Barış Uçar', 'attendee', TRUE, '2026-10-13 07:03:00', NULL),
 (20, 'gizem.ates@example.com', 'scrypt:32768:8:1$aMq9TSwZ7dsfTqg5$00deddf70bf88b3e146794a8c723bec3fdb1233164fbf4ae46e0ecbe1b5f9fca4f8d30f8d45ef302f6d72d6cd61d137259d863697b943345481811bf0fae5986', 'Gizem Ateş', 'attendee', TRUE, '2026-10-15 11:06:00', NULL),
 (21, 'tolga.sen@example.com', 'scrypt:32768:8:1$pPgV7qWPwVRFv7qa$fbf726dc62cbf8349b9a901a559fa5c4143b661009396bab0ab82d567b14dd18350ea723b2deb12b9a1d3a25605cfaed9f685d81b376c185d7a72bd917330864', 'Tolga Şen', 'attendee', TRUE, '2026-10-17 18:10:00', NULL),
 (22, 'ceren.yalcin@example.com', 'scrypt:32768:8:1$F8ow8ToSwVK5XUfQ$76c8cfbd3a8ceb141264a447fc394e324b92924ef8b011ed4657d4064a0c8a0c0ad45a9d718ebf13708fb5030deb3750f5e82bcd2a214e0225f80479fdee90c2', 'Ceren Yalçın', 'attendee', TRUE, '2026-10-19 13:58:00', NULL),
 (23, 'murat.gunes@example.com', 'scrypt:32768:8:1$Pk11XyLQUUv5MyuC$5b8aa0f2def1e9b969e6f73c1ba12820ca96ac28cef53fe1c407bdf295e82548c40a8381e7e2d08e9e412597ff4b6e06772ca7e5fc7f5e0390dd4a3e7c369702', 'Murat Güneş', 'attendee', TRUE, '2026-10-21 10:52:00', NULL),
 (24, 'defne.tekin@example.com', 'scrypt:32768:8:1$4oQiCgsVj3jV8bEI$ed632a0c70983b456d1937acd1bcece0ca8fc499e213718af37d72d4c0705c0a99089b2123038315d24021f7309d09dbdd3cd7a9ebed2a6189f56a14ccaeb08f', 'Defne Tekin', 'attendee', TRUE, '2026-10-23 13:10:00', NULL),
 (25, 'arda.bulut@example.com', 'scrypt:32768:8:1$nMxzKsj1LNMpy9bN$a403479839f54c9961daf7ae66a038e8d42352a20e820f82685fb835b7dae2185257abf5f66f03e88dbf1e154dd5cd03d510e535114cca1cbb1a041fe2a1ee3f', 'Arda Bulut', 'attendee', TRUE, '2026-10-25 19:55:00', NULL),
 (26, 'pinar.kaplan@example.com', 'scrypt:32768:8:1$dE38izupedeDQcBT$14f16afbab3ebc81bde3eba97a798f7a1c73a3c6e82b7eb96eae5c6adcc7903b1403d49d6887d78311b2b15bf51be9c22662d9d6628cca55c0c58be55566a462', 'Pınar Kaplan', 'attendee', TRUE, '2026-10-27 20:19:00', NULL),
 (27, 'serkan.avci@example.com', 'scrypt:32768:8:1$4irs4rGS8ONE22mT$8877d2b14f44a24dd3254c0c23ee6620c67506b4e01e7e6797a602b89d8ccaef5ada64462a66c6152565f5a6adb49a4515004df9e8086bfeaf3d2d583818bd76', 'Serkan Avcı', 'attendee', TRUE, '2026-10-29 11:05:00', NULL),
 (28, 'ezgi.karaca@example.com', 'scrypt:32768:8:1$kv6JldDJVl3KDTde$92f5fa123338d55768a600537b1e2c8ad3243216f8b8deb0190d8783206f42688fc029b56928f1cc56838834ba9ddac95ee5d14f80f1ff0450eb9a7bec7f9460', 'Ezgi Karaca', 'attendee', TRUE, '2026-10-30 15:10:00', NULL),
 (29, 'onur.cetin@example.com', 'scrypt:32768:8:1$ua8A4n2pLZU2GQWz$5b87154556ba8d742bfe593fece818797c9cf575a888139356fd4d96bf81ea333180d6480e286b0f80401ebeb54cc0cefa41eaa2a07e7b8f40085d61b753efb6', 'Onur Çetin', 'attendee', TRUE, '2026-10-31 14:58:00', NULL),
 (30, 'damla.turan@example.com', 'scrypt:32768:8:1$6DPZ6li5ORKfuCYG$ff4971b459b869034d1649097a0f1aa7129d8368fa2eccc468ea6c1858659b23451d58f37606b10812752c5b0df0083b3410138610cb467fa0d4063516275242', 'Damla Turan', 'attendee', TRUE, '2026-11-02 06:10:00', NULL),
 (31, 'hakan.isik@example.com', 'scrypt:32768:8:1$VOiq7ZFH7to8tzx6$e7aaab65fad54704f6ceb971823931dc96f96eda05d56d0f75296389fb5ed266b64eabad6bd130ef33a8acfac9efe8c25b358bec23f374f9d6ddc7378557e276', 'Hakan Işık', 'attendee', TRUE, '2026-11-04 04:28:00', NULL),
 (32, 'nazli.erol@example.com', 'scrypt:32768:8:1$VIy4BIMUuwXldBAV$638ff088d259841e75d36f4c47e977b8f8eb22902fbc2f3057d3c84f553e5dac858908ff497dd128ad100d9275e0d880ac4aeba8d3f0f40264be5041d6fc958b', 'Nazlı Erol', 'attendee', TRUE, '2026-11-05 16:21:00', NULL),
 (33, 'cem.bozkurt@example.com', 'scrypt:32768:8:1$6Dac09RivUIGqT6S$450abe13c3c00208db5bb72ced9e723e08ed32c080cd5139258133f6ed70e2852d8f4b745f01e8df8f646c932e430ffcd0fcad940546eab38cf02e152ab82a0a', 'Cem Bozkurt', 'attendee', TRUE, '2026-11-07 06:55:00', NULL),
 (34, 'melis.sari@example.com', 'scrypt:32768:8:1$DzqeLPXRTdILoBAc$3ce1f8a7ba2b6acc40cf7dcc2a833bd1ad5cecfc2312f6fcdc7545db70814813a4b34b156cf78e4721963b9854454088020b466560523eb08667f0e6073b933f', 'Melis Sarı', 'attendee', TRUE, '2026-11-09 06:35:00', NULL),
 (35, 'yusuf.kocak@example.com', 'scrypt:32768:8:1$2guzGBAxtRsU0RRg$ed5de97556b3de9b0cf119e5d27a9d118918e8d9dc35a90465610495def736f76690f2b590d43997dbdce508d1756449bec958e9cc9a564d20d57b3b5f9662aa', 'Yusuf Koçak', 'attendee', TRUE, '2026-11-10 17:43:00', NULL),
 (36, 'asli.duman@example.com', 'scrypt:32768:8:1$DHSf5Qa4g1ALcaiP$6d2f1fcccb3d7c206a7c8d2754003d3ba9e5645e591b8f0a9e240106b68b2c2fc35237e4c1405be008c6b7cf892f0214d44d286cf33946a9d84bd8c6dd33aaed', 'Aslı Duman', 'attendee', TRUE, '2026-11-11 14:58:00', NULL),
 (37, 'efe.aslan@example.com', 'scrypt:32768:8:1$XbqfX8cbppcCt5Zy$9e4ba9d1ca4c284eb759fb7ec495e2f77a2ce364fad696f6c77ec27229d4f9aa53d9769a5a397d5d6f713f73cd225dff3286168aa1cb554b74ecd3c453fa3fee', 'Efe Aslan', 'attendee', TRUE, '2026-11-12 11:58:00', NULL),
 (38, 'sude.keskin@example.com', 'scrypt:32768:8:1$oIFEa09maRA34sX1$5ea8d86ef347154315b7de740bcc4c8e0c4c5bf0070692bf471d79b775ed87050c5d4698be1641f5aabef2776581e6d20cc38f4c63c215d4f1dda84fc5103814', 'Sude Keskin', 'attendee', TRUE, '2026-11-14 14:23:00', NULL),
 (39, 'berk.altun@example.com', 'scrypt:32768:8:1$rkZvttjHUdIg5urt$5aa654248ee3baa82a670ea434bc02df75826896eb9a87a15ed343e41aaf2a2805c8e7179f7eb336b2d5319dc38892304747c6c3f006e1521adbe35b6355ef39', 'Berk Altun', 'attendee', TRUE, '2026-11-15 15:56:00', NULL),
 (40, 'ilgaz.tunc@example.com', 'scrypt:32768:8:1$Y3K0htVSd1tWx6j5$bc204f1f28a5c5480643eb5ef440047c5b27f0a98cc97ec4c52d43f43f043760854a71ca3e9eb07f2b07fac2553af9d3a53e1ed2cc571b8cf6a0959b07a2c9f1', 'Ilgaz Tunç', 'attendee', TRUE, '2026-11-17 18:06:00', NULL);

INSERT INTO organizer_profiles
 (user_id, organization_name, description, website, contact_phone, status, applied_at, reviewed_at, reviewed_by) VALUES
 (3, 'Kadıköy Sahne Kolektifi', 'Independent theatre and stand-up nights in Kadıköy.', 'https://example.com/kadikoy-sahne', '+90 216 555 0101', 'approved', '2026-09-04 10:00:00', '2026-09-06 12:00:00', 1),
 (4, 'Boğaziçi Müzik Atölyesi', 'Acoustic concerts and music workshops.', 'https://example.com/bogazici-muzik', '+90 212 555 0202', 'approved', '2026-09-06 09:30:00', '2026-09-07 15:45:00', 1),
 (5, 'Moda Fotoğraf Kulübü', 'Photo walks and exhibitions.', NULL, NULL, 'pending', '2026-11-15 20:00:00', NULL, NULL),
 (6, 'Gece Koşucuları', 'Night running events.', 'https://example.com/gece-kosuculari', NULL, 'rejected', '2026-10-01 19:00:00', '2026-10-03 10:20:00', 1),
 (9, 'Galata Caz Gecesi', 'Weekly jazz nights and jam sessions in Beyoğlu.', 'https://example.com/galata-caz', '+90 212 555 0909', 'approved', '2026-09-24 10:00:00', '2026-09-26 11:30:00', 1),
 (10, 'Üsküdar Kitap ve Söyleşi', 'Book talks, author meetings and reading clubs.', 'https://example.com/uskudar-kitap', '+90 216 555 1010', 'approved', '2026-09-26 14:00:00', '2026-09-29 09:15:00', 1);


-- =====================================================================
-- Ufuk Talha Can Güngör — venues, event_categories
-- =====================================================================

-- 10 venues with fixed IDs for the events module.
INSERT INTO venues
 (venue_id, name, address, city, capacity, created_by, is_active) VALUES
 (1, 'Mavi Sahne', 'Kadıköy, Moda Caddesi No: 12', 'İstanbul', 800, 3, TRUE),
 (2, 'Kuzey Konser Salonu', 'Beşiktaş, Barbaros Bulvarı No: 45', 'İstanbul', 1500, 4, TRUE),
 (3, 'Ada Kültür Merkezi', 'Üsküdar, Sahil Caddesi No: 18', 'İstanbul', 650, 10, TRUE),
 (4, 'Anadolu Kongre Merkezi', 'Çankaya, Kültür Sokak No: 8', 'Ankara', 1200, 3, TRUE),
 (5, 'Rota Atölye Merkezi', 'Beyoğlu, Galata Sokak No: 21', 'İstanbul', 250, 9, TRUE),
 (6, 'Yeşil Açık Hava Sahnesi', 'Konak, Park Caddesi No: 32', 'İzmir', 2500, 4, TRUE),
 (7, 'Pera Etkinlik Salonu', 'Beyoğlu, Meşrutiyet Caddesi No: 16', 'İstanbul', 500, 9, TRUE),
 (8, 'Trakya Kültür Salonu', 'Süleymanpaşa, Cumhuriyet Caddesi No: 24', 'Tekirdağ', 700, 10, TRUE),
 (9, 'Akdeniz Sanat Merkezi', 'Muratpaşa, Sanat Sokak No: 10', 'Antalya', 900, 3, TRUE),
 (10, 'Ufuk Performans Merkezi', 'Nilüfer, Kültür Caddesi No: 36', 'Bursa', 1000, 4, TRUE);

-- 8 active event categories with fixed IDs.
INSERT INTO event_categories
 (category_id, name, description, is_active) VALUES
 (1, 'Concert', 'Live music performances and concerts.', TRUE),
 (2, 'Theatre', 'Theatre plays and stage performances.', TRUE),
 (3, 'Workshop', 'Educational and interactive workshops.', TRUE),
 (4, 'Festival', 'Music, culture and community festivals.', TRUE),
 (5, 'Exhibition', 'Art, photography and cultural exhibitions.', TRUE),
 (6, 'Stand-up', 'Stand-up comedy performances.', TRUE),
 (7, 'Sports', 'Sports competitions and physical activities.', TRUE),
 (8, 'Conference', 'Conferences, seminars and professional talks.', TRUE);


-- =====================================================================
-- Mustafa Kerem Erten — events, ticket_types
-- =====================================================================


-- =====================================================================
-- Salih Yiğit Dönmez — orders, tickets
-- =====================================================================


-- =====================================================================
-- Bünyamin Tokdemir — follows, favorites
-- =====================================================================

-- Small repeatable social fixture. Populate eligible parents first.
-- IDs are selected from existing rows, not assumed to start at 1.
-- These are smoke examples; the bulk row targets are in the module design.
START TRANSACTION;

INSERT INTO follows (user_id, organizer_id, created_at)
SELECT u.user_id, op.user_id, NOW()
FROM (SELECT user_id FROM users WHERE is_active = TRUE ORDER BY user_id LIMIT 5) u
CROSS JOIN (
    SELECT op.user_id FROM organizer_profiles op
    JOIN users owner ON owner.user_id = op.user_id
    WHERE op.status = 'approved' AND owner.is_active = TRUE
    ORDER BY op.user_id LIMIT 3
) op
LEFT JOIN follows existing
  ON existing.user_id = u.user_id AND existing.organizer_id = op.user_id
WHERE existing.user_id IS NULL
  AND u.user_id <> op.user_id;

INSERT INTO favorites (user_id, event_id, created_at)
SELECT u.user_id, e.event_id, NOW()
FROM (SELECT user_id FROM users WHERE is_active = TRUE ORDER BY user_id LIMIT 5) u
CROSS JOIN (
    SELECT e.event_id FROM events e
    JOIN organizer_profiles op ON op.user_id = e.organizer_id
    JOIN users owner ON owner.user_id = op.user_id
    WHERE e.status = 'published' AND op.status = 'approved'
      AND owner.is_active = TRUE
    ORDER BY e.event_id LIMIT 5
) e
LEFT JOIN favorites existing
  ON existing.user_id = u.user_id AND existing.event_id = e.event_id
WHERE existing.user_id IS NULL;

COMMIT;


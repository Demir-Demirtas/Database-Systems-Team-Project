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


-- =====================================================================
-- Mustafa Kerem Erten — events, ticket_types
-- =====================================================================


-- =====================================================================
-- Salih Yiğit Dönmez — orders, tickets
-- =====================================================================
-- 40 orders and 80 tickets, bought by users 2 and 11-40 (README ID plan).
-- The user accounts were created from September on, so tickets are only sold for
-- types whose sales period is after that: event 10 (types 19-20), 11 (21-23),
-- 12 (24), 13 (25-26) and 14 (28).
-- Each order is for one event and is placed after the user signed up, inside the
-- sales period. Orders 6, 16, 22, 28 and 35 were cancelled before the event.
-- Event 10 is already over, so most of its tickets are checked in (some people
-- did not come). The VIP tickets of event 11 are sold out; no type is over quota.
-- Ticket codes follow the rule in schema.sql (A-Z and 2-9, no O and I).

INSERT INTO orders (order_id, user_id, payment_method, status, created_at, cancelled_at) VALUES
(1, 2, 'credit_card', 'paid', '2026-09-06 09:52:00', NULL),
(2, 11, 'debit_card', 'paid', '2026-10-04 19:37:00', NULL),
(3, 12, 'credit_card', 'paid', '2026-10-11 07:46:00', NULL),
(4, 13, 'debit_card', 'paid', '2026-10-06 17:39:00', NULL),
(5, 14, 'credit_card', 'paid', '2026-10-08 10:28:00', NULL),
(6, 15, 'credit_card', 'cancelled', '2026-10-16 10:42:00', '2026-10-16 14:55:00'),
(7, 16, 'credit_card', 'paid', '2026-10-17 15:27:00', NULL),
(8, 17, 'credit_card', 'paid', '2026-10-14 12:23:00', NULL),
(9, 18, 'credit_card', 'paid', '2026-10-11 08:35:00', NULL),
(10, 19, 'debit_card', 'paid', '2026-10-17 11:04:00', NULL),
(11, 11, 'credit_card', 'paid', '2026-11-03 21:46:00', NULL),
(12, 20, 'credit_card', 'paid', '2026-11-25 12:30:00', NULL),
(13, 21, 'credit_card', 'paid', '2026-11-16 03:16:00', NULL),
(14, 22, 'credit_card', 'paid', '2026-11-26 19:47:00', NULL),
(15, 23, 'credit_card', 'paid', '2026-11-25 16:04:00', NULL),
(16, 24, 'credit_card', 'cancelled', '2026-11-11 16:14:00', '2026-11-12 03:16:00'),
(17, 25, 'credit_card', 'paid', '2026-11-24 00:26:00', NULL),
(18, 26, 'credit_card', 'paid', '2026-11-27 16:17:00', NULL),
(19, 27, 'credit_card', 'paid', '2026-11-21 11:17:00', NULL),
(20, 28, 'credit_card', 'paid', '2026-11-29 17:43:00', NULL),
(21, 29, 'debit_card', 'paid', '2026-11-18 19:23:00', NULL),
(22, 30, 'credit_card', 'cancelled', '2026-11-05 17:51:00', '2026-11-06 22:21:00'),
(23, 31, 'debit_card', 'paid', '2026-11-06 16:07:00', NULL),
(24, 2, 'debit_card', 'paid', '2026-11-14 10:08:00', NULL),
(25, 32, 'bank_transfer', 'paid', '2026-11-09 00:23:00', NULL),
(26, 33, 'debit_card', 'paid', '2026-11-23 15:30:00', NULL),
(27, 34, 'credit_card', 'paid', '2026-11-13 20:31:00', NULL),
(28, 35, 'bank_transfer', 'cancelled', '2026-11-15 10:08:00', '2026-11-16 23:01:00'),
(29, 36, 'credit_card', 'paid', '2026-11-28 15:52:00', NULL),
(30, 12, 'credit_card', 'paid', '2026-11-26 02:22:00', NULL),
(31, 37, 'debit_card', 'paid', '2026-11-28 05:24:00', NULL),
(32, 38, 'credit_card', 'paid', '2026-11-28 12:00:00', NULL),
(33, 39, 'credit_card', 'paid', '2026-11-28 21:37:00', NULL),
(34, 40, 'debit_card', 'paid', '2026-11-29 03:49:00', NULL),
(35, 13, 'credit_card', 'cancelled', '2026-11-28 13:55:00', '2026-11-29 16:16:00'),
(36, 14, 'bank_transfer', 'paid', '2026-11-29 07:10:00', NULL),
(37, 16, 'debit_card', 'paid', '2026-11-29 08:56:00', NULL),
(38, 17, 'credit_card', 'paid', '2026-11-29 15:05:00', NULL),
(39, 18, 'credit_card', 'paid', '2026-11-29 06:42:00', NULL),
(40, 19, 'credit_card', 'paid', '2026-11-28 22:37:00', NULL);

INSERT INTO tickets (ticket_id, order_id, ticket_type_id, ticket_code, checked_in_at) VALUES
(1, 1, 19, 'NZXNAJ5UHMKE', '2026-10-17 20:07:00'),
(2, 1, 19, 'VXQFLPK9E6TS', '2026-10-17 20:06:00'),
(3, 2, 19, 'JET79ZTRYZKG', NULL),
(4, 2, 19, 'YSSC7Q896NP2', '2026-10-17 20:37:00'),
(5, 2, 20, 'S7A8UP7DFV6A', NULL),
(6, 3, 20, 'Z9WD7NZWLT2A', '2026-10-17 20:28:00'),
(7, 3, 20, '2KSS8N8FTGAJ', '2026-10-17 20:30:00'),
(8, 4, 19, '82QQH2HJBBZX', '2026-10-17 20:51:00'),
(9, 4, 19, 'U85QTP655AJ3', '2026-10-17 20:09:00'),
(10, 5, 19, 'N98R7DV84D4B', '2026-10-17 20:31:00'),
(11, 6, 20, '93U5YDK6SQWT', NULL),
(12, 6, 20, 'J3PATTXKCD9Y', NULL),
(13, 7, 19, 'MBDV5SF8RWB2', NULL),
(14, 7, 19, '36RCYJRGLWS8', '2026-10-17 20:52:00'),
(15, 8, 19, 'QPGZZG3Q8V8C', '2026-10-17 20:48:00'),
(16, 8, 19, 'MV9LNNAGUDEL', NULL),
(17, 8, 20, '3MHSRCHENG7G', '2026-10-17 20:21:00'),
(18, 8, 20, '2BWWUJWA3C47', '2026-10-17 20:25:00'),
(19, 9, 19, 'GMFYENFK4TQX', '2026-10-17 20:09:00'),
(20, 10, 20, 'NU35XB5J32F5', NULL),
(21, 11, 21, 'GBQXK5NYLSLW', NULL),
(22, 11, 21, 'YUXPT4WXPZJ5', NULL),
(23, 12, 23, '2ZYJQ5DAGRC4', NULL),
(24, 12, 23, '3A42FJ3A9EDQ', NULL),
(25, 13, 21, '7RPAVWUBR7DU', NULL),
(26, 13, 21, '9YSHMW54ZSRY', NULL),
(27, 13, 21, '6CJXY8YAL5WL', NULL),
(28, 14, 22, 'GXXBHT8P5WFB', NULL),
(29, 14, 22, 'MS36WNC5S8GA', NULL),
(30, 15, 23, '3KEGU4EACJ6F', NULL),
(31, 15, 23, '52SAEGRXZUE4', NULL),
(32, 15, 23, '397TXRL828MV', NULL),
(33, 15, 23, '3KE9S2YWB7KR', NULL),
(34, 16, 21, 'XJSCL4E3QNVA', NULL),
(35, 16, 21, '2DBZLEPA5S9U', NULL),
(36, 16, 22, 'LCFPUQ7FLC3E', NULL),
(37, 17, 21, 'TT4A4SDJGKZT', NULL),
(38, 18, 23, 'D9Q6GKKK3P9B', NULL),
(39, 18, 23, 'R94M37B539CW', NULL),
(40, 19, 22, 'XYJZDBDC3X83', NULL),
(41, 19, 22, 'C33XZGWBY3C2', NULL),
(42, 20, 21, '535Y5BHTG5FH', NULL),
(43, 20, 21, '333USMB3DYF3', NULL),
(44, 20, 21, 'SBSNXHTVV9F4', NULL),
(45, 21, 23, 'RZL7KS9C2NFL', NULL),
(46, 21, 23, 'BF4C6Q4Y4U24', NULL),
(47, 22, 21, '2YC2Q83MF6MH', NULL),
(48, 22, 21, 'YJFX6EDBDFZA', NULL),
(49, 23, 22, '6HQCXANA6YMF', NULL),
(50, 24, 21, 'VGQM992PU43S', NULL),
(51, 25, 24, '7DD4PQCCJ4MM', NULL),
(52, 25, 24, 'CLSCYD5VMAHC', NULL),
(53, 26, 24, 'Q73SNVP2J3T8', NULL),
(54, 27, 24, 'LDKTJR26JVB4', NULL),
(55, 27, 24, 'UUW6CYMKM5LG', NULL),
(56, 28, 24, 'PSJCV5HQLXBR', NULL),
(57, 29, 24, '4KEA49MRSWPD', NULL),
(58, 29, 24, 'G8ZVENVSUTCM', NULL),
(59, 30, 24, 'RHSQ87STPHMW', NULL),
(60, 30, 24, '4DPPQ4FM2Y2L', NULL),
(61, 31, 24, 'ZHDARELHFNGZ', NULL),
(62, 32, 25, 'SPJTG2HX4UG5', NULL),
(63, 32, 25, 'U29LAF27XD6G', NULL),
(64, 32, 26, '6MRHW7NPFTD3', NULL),
(65, 33, 26, 'PZ4YCRM5VRJD', NULL),
(66, 33, 26, 'W64HFTSBSV8X', NULL),
(67, 34, 25, '4F8EMH8LCYAH', NULL),
(68, 34, 25, 'T7FQLBY7SXM7', NULL),
(69, 34, 25, 'D2RNXXMXZ3J3', NULL),
(70, 35, 25, 'LDFV3N5Y863Z', NULL),
(71, 36, 26, '4V6AR6H42KKL', NULL),
(72, 36, 26, 'WYEQY9HDCFG8', NULL),
(73, 37, 28, 'QVX9XCLBAZAM', NULL),
(74, 37, 28, 'HYYMLLYNB9ZA', NULL),
(75, 38, 28, '8BZR95FPYPYA', NULL),
(76, 39, 28, 'D4VBZWYJW2KD', NULL),
(77, 39, 28, 'ZDE2NTP3HH8S', NULL),
(78, 39, 28, '6QCMK764PVNA', NULL),
(79, 40, 28, 'RM935AW2ASX2', NULL),
(80, 40, 28, 'UQBR5SPQKBJ9', NULL);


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

